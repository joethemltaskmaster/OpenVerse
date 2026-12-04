[CmdletBinding()]
param(
    [string]$VideoPsalmExe = 'C:\Program Files (x86)\VideoPsalm\VideoPsalm.exe',
    [string]$InputVpc = 'C:\Users\Public\Documents\VideoPsalm\SongBooks\SOF Christmas.vpc',
    [string]$OutputJson = ''
)

$ErrorActionPreference = 'Stop'

function Get-ReflectionProperty {
    param(
        [Parameter(Mandatory)] [System.Type]$Type,
        [Parameter(Mandatory)] [string]$Name,
        [System.Type[]]$IndexerParameterTypes = @()
    )

    $flags = [System.Reflection.BindingFlags]::Public -bor
             [System.Reflection.BindingFlags]::NonPublic -bor
             [System.Reflection.BindingFlags]::Instance -bor
             [System.Reflection.BindingFlags]::Static

    # GetProperty(name) can throw AmbiguousMatchException when a type has
    # overloaded indexers (DotNetZip's ZipFile has more than one Item indexer).
    # Enumerate properties and select the exact name/index signature instead.
    $propertyMatches = @(
        $Type.GetProperties($flags) | Where-Object {
            if ($_.Name -ne $Name) { return $false }
            $indexParameters = $_.GetIndexParameters()
            if ($indexParameters.Length -ne $IndexerParameterTypes.Length) { return $false }
            for ($i = 0; $i -lt $indexParameters.Length; $i++) {
                if ($indexParameters[$i].ParameterType -ne $IndexerParameterTypes[$i]) {
                    return $false
                }
            }
            return $true
        }
    )

    if ($propertyMatches.Count -gt 1) {
        throw "Property '$Name' on '$($Type.FullName)' is still ambiguous for the requested index signature."
    }
    if ($propertyMatches.Count -eq 0) { return $null }
    return $propertyMatches[0]
}

function Get-VideoPsalmZipType {
    param(
        [System.Reflection.Assembly]$VideoPsalmAssembly,
        [string]$ApplicationDirectory
    )

    $loadedAssemblies = [AppDomain]::CurrentDomain.GetAssemblies()
    foreach ($assembly in $loadedAssemblies) {
        $type = $assembly.GetType('Ionic.Zip.ZipFile', $false, $false)
        if ($null -ne $type) { return $type }
    }

    # Load the ZIP dependency from the VideoPsalm installation directory.
    foreach ($dll in Get-ChildItem -LiteralPath $ApplicationDirectory -Filter '*.dll' -File) {
        try {
            $assemblyName = [System.Reflection.AssemblyName]::GetAssemblyName($dll.FullName)
            if ($assemblyName.Name -like 'Ionic.Zip*') {
                $loaded = [System.Reflection.Assembly]::LoadFrom($dll.FullName)
                $type = $loaded.GetType('Ionic.Zip.ZipFile', $false, $false)
                if ($null -ne $type) { return $type }
            }
        }
        catch {
            # Ignore unrelated or native DLLs and continue looking.
        }
    }

    # Some installations may expose the ZIP library under a different DLL name.
    foreach ($reference in $VideoPsalmAssembly.GetReferencedAssemblies()) {
        if ($reference.Name -like 'Ionic.Zip*') {
            $candidatePath = Join-Path $ApplicationDirectory ($reference.Name + '.dll')
            if (Test-Path -LiteralPath $candidatePath) {
                $loaded = [System.Reflection.Assembly]::LoadFrom($candidatePath)
                $type = $loaded.GetType('Ionic.Zip.ZipFile', $false, $false)
                if ($null -ne $type) { return $type }
            }
        }
    }

    return $null
}

if (-not (Test-Path -LiteralPath $VideoPsalmExe -PathType Leaf)) {
    throw "VideoPsalm executable not found: $VideoPsalmExe`nEdit -VideoPsalmExe to match your installation."
}
if (-not (Test-Path -LiteralPath $InputVpc -PathType Leaf)) {
    throw "Input VPC file not found: $InputVpc`nEdit -InputVpc to point to your .vpc file."
}

$applicationDirectory = Split-Path -Parent (Resolve-Path -LiteralPath $VideoPsalmExe).Path
if ([string]::IsNullOrWhiteSpace($OutputJson)) {
    $baseName = [System.IO.Path]::GetFileNameWithoutExtension($InputVpc)
    $OutputJson = Join-Path (Split-Path -Parent (Resolve-Path -LiteralPath $InputVpc).Path) ($baseName + '.decoded.json')
}

$videoPsalmAssembly = [System.Reflection.Assembly]::LoadFrom((Resolve-Path -LiteralPath $VideoPsalmExe).Path)
$extensionType = $videoPsalmAssembly.GetType('VideoPsalm.Extension', $false, $false)
if ($null -eq $extensionType) {
    throw 'Could not find VideoPsalm.Extension in VideoPsalm.exe.'
}

$staticFlags = [System.Reflection.BindingFlags]::Public -bor [System.Reflection.BindingFlags]::NonPublic -bor [System.Reflection.BindingFlags]::Static
$passwordMethod = $extensionType.GetMethod(
    'GetFileName',
    $staticFlags,
    $null,
    [Type[]]@(),
    $null
)
if ($null -eq $passwordMethod) {
    throw 'Could not find the parameterless static Extension.GetFileName() method.'
}

# Ask VideoPsalm itself to generate its ZIP password. Do not print or persist it.
$zipPassword = [string]$passwordMethod.Invoke($null, [object[]]@())
if ([string]::IsNullOrEmpty($zipPassword)) {
    throw 'VideoPsalm returned an empty ZIP password.'
}

$zipFileType = Get-VideoPsalmZipType -VideoPsalmAssembly $videoPsalmAssembly -ApplicationDirectory $applicationDirectory
if ($null -eq $zipFileType) {
    throw "Could not locate Ionic.Zip.ZipFile in '$applicationDirectory'. Check that the VideoPsalm installation includes its ZIP dependency."
}

$zip = $null
$memoryStream = $null
try {
    $constructor = $zipFileType.GetConstructor([Type[]]@([string]))
    if ($null -eq $constructor) {
        throw 'Could not find the Ionic.Zip.ZipFile(string fileName) constructor.'
    }
    $zip = $constructor.Invoke([object[]]@((Resolve-Path -LiteralPath $InputVpc).Path))

    $unicodeProperty = Get-ReflectionProperty -Type $zipFileType -Name 'UseUnicodeAsNecessary'
    if ($null -ne $unicodeProperty -and $unicodeProperty.CanWrite) {
        $unicodeProperty.SetValue($zip, $true, $null)
    }

    $countProperty = Get-ReflectionProperty -Type $zipFileType -Name 'Count'
    $entryCount = [int]$countProperty.GetValue($zip, $null)
    if ($entryCount -lt 1) {
        throw 'The VPC archive contains no entries.'
    }

    $itemProperty = Get-ReflectionProperty -Type $zipFileType -Name 'Item' -IndexerParameterTypes ([Type[]]@([int]))
    if ($null -eq $itemProperty) {
        throw 'Could not access the first ZIP entry (Item[0]).'
    }
    $entry = $itemProperty.GetValue($zip, [object[]]@([int]0))
    $entryNameProperty = Get-ReflectionProperty -Type ($entry.GetType()) -Name 'FileName'
    if ($null -eq $entryNameProperty) { $entryNameProperty = Get-ReflectionProperty -Type ($entry.GetType()) -Name 'FileNameInArchive' }
    $entryName = if ($null -ne $entryNameProperty) { [string]$entryNameProperty.GetValue($entry, $null) } else { '(entry name unavailable)' }

    # Construct the stream through Activator and explicitly unwrap the underlying .NET object
    # before passing it through reflection. PowerShell's PSObject wrapper cannot be supplied
    # as a System.IO.Stream argument to MethodInfo.Invoke().
    $memoryStream = [System.Activator]::CreateInstance([System.IO.MemoryStream])
    $extractMethod = $null
    foreach ($method in $entry.GetType().GetMethods([System.Reflection.BindingFlags]::Public -bor [System.Reflection.BindingFlags]::Instance)) {
        if ($method.Name -ne 'ExtractWithPassword') { continue }
        $parameters = $method.GetParameters()
        if ($parameters.Length -eq 2 -and
            $parameters[0].ParameterType.IsAssignableFrom([System.IO.MemoryStream]) -and
            $parameters[1].ParameterType -eq [string]) {
            $extractMethod = $method
            break
        }
    }
    if ($null -eq $extractMethod) {
        throw 'Could not find ExtractWithPassword(Stream, string) on the first ZIP entry.'
    }

    # Decrypt/extract the first entry, matching VideoPsalm FromFile<T>().
    # MethodInfo.Invoke() bypasses PowerShell's normal binder, so pass the raw .NET
    # MemoryStream object rather than its System.Management.Automation.PSObject wrapper.
    $invokeArguments = [object[]]::new(2)
    $invokeArguments[0] = $memoryStream.PSObject.BaseObject
    $invokeArguments[1] = [string]$zipPassword
    if ($invokeArguments[0] -isnot [System.IO.Stream]) {
        throw "Internal error: extraction argument is '$($invokeArguments[0].GetType().FullName)', not System.IO.Stream."
    }
    [void]$extractMethod.Invoke($entry.PSObject.BaseObject, $invokeArguments)
    $bytes = $memoryStream.ToArray()
    if ($bytes.Length -eq 0) {
        throw 'The first ZIP entry was extracted but contained zero bytes.'
    }

    # Save the exact extracted bytes; ToByteArray() in VideoPsalm uses UTF-8 without a BOM.
    [System.IO.File]::WriteAllBytes($OutputJson, $bytes)

    $utf8 = [System.Text.UTF8Encoding]::new($false, $true)
    $jsonText = $utf8.GetString($bytes)
    $jsonForValidation = $jsonText.TrimStart([char]0xFEFF).TrimEnd([char]0)

    Write-Host ''
    Write-Host 'VideoPsalm VPC extraction succeeded.' -ForegroundColor Green
    Write-Host "Archive:       $InputVpc"
    Write-Host "Entry count:   $entryCount"
    Write-Host "Extracted:     $entryName"
    Write-Host "Bytes written: $($bytes.Length)"
    Write-Host "Output JSON:   $OutputJson"

    try {
        $null = ConvertFrom-Json -InputObject $jsonForValidation -ErrorAction Stop
        Write-Host 'JSON validation: PASS' -ForegroundColor Green
    }
    catch {
        Write-Warning "The entry was decrypted and saved, but PowerShell's strict JSON parser rejected it: $($_.Exception.Message). The file may use VideoPsalm-specific JSON syntax; the extracted bytes have been preserved for inspection."
    }
}
finally {
    if ($null -ne $memoryStream) { $memoryStream.Dispose() }
    if ($null -ne $zip -and $zip -is [System.IDisposable]) { $zip.Dispose() }
    $zipPassword = $null
}
