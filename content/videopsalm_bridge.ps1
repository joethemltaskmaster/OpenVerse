[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$VideoPsalmExe,
    [Parameter(Mandatory = $true)]
    [string]$InputVpc,
    [Parameter(Mandatory = $true)]
    [string]$OutputJson
)

$ErrorActionPreference = 'Stop'

if (-not (Test-Path -LiteralPath $VideoPsalmExe -PathType Leaf)) {
    throw "VideoPsalm executable not found: $VideoPsalmExe"
}
if (-not (Test-Path -LiteralPath $InputVpc -PathType Leaf)) {
    throw "VPC file not found: $InputVpc"
}

$videoPsalmExePath = (Resolve-Path -LiteralPath $VideoPsalmExe).Path
$inputVpcPath = (Resolve-Path -LiteralPath $InputVpc).Path
$outputPath = [System.IO.Path]::GetFullPath($OutputJson)

# Do not load System.Web.Extensions or depend on JavaScriptSerializer.
# VideoPsalm's SongBook exposes case-colliding members (isDisplayed/IsDisplayed),
# so all VideoPsalm object access stays inside this C# helper. PowerShell only
# receives a plain status string and file paths.
if (-not ('OpenVerseVideoPsalmBridgeV4' -as [type])) {
    Add-Type -Language CSharp -TypeDefinition @'
using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Reflection;
using System.Text;

public static class OpenVerseVideoPsalmBridgeV4
{
    public static string ExportSongBook(string videoPsalmExe, string inputVpc, string outputJson)
    {
        string appDirectory = Path.GetDirectoryName(Path.GetFullPath(videoPsalmExe));
        ResolveEventHandler resolver = delegate(object sender, ResolveEventArgs args)
        {
            string simpleName = new AssemblyName(args.Name).Name;
            string candidate = Path.Combine(appDirectory, simpleName + ".dll");
            if (!File.Exists(candidate)) return null;
            try { return Assembly.LoadFrom(candidate); }
            catch { return null; }
        };

        AppDomain.CurrentDomain.AssemblyResolve += resolver;
        try
        {
            Assembly application = Assembly.LoadFrom(Path.GetFullPath(videoPsalmExe));
            Type loaderType = FindType(application, "VideoPsalm.VideoPsalmJSon", "VideoPsalmJSon");
            Type songBookType = FindType(application, "VideoPsalm.SongBook", "SongBook");
            if (loaderType == null)
                throw new InvalidOperationException("Could not locate VideoPsalm.VideoPsalmJSon in VideoPsalm.exe.");
            if (songBookType == null)
                throw new InvalidOperationException("Could not locate VideoPsalm.SongBook in VideoPsalm.exe.");

            MethodInfo fromFile = FindFromFileMethod(loaderType);
            if (fromFile == null)
                throw new InvalidOperationException("Could not locate FromFile<T>(string, bool) in VideoPsalm.");

            object songBook;
            try
            {
                songBook = fromFile.MakeGenericMethod(new Type[] { songBookType })
                    .Invoke(null, new object[] { Path.GetFullPath(inputVpc), false });
            }
            catch (TargetInvocationException ex)
            {
                Exception cause = ex.InnerException ?? ex;
                throw new InvalidOperationException("VideoPsalm FromFile<SongBook>() failed: " + cause.Message, cause);
            }

            if (songBook == null)
                throw new InvalidOperationException("VideoPsalm returned an empty songbook.");

            object songCollection = GetExactProperty(songBook, "Items");
            if (songCollection == null)
                songCollection = GetExactProperty(songBook, "Songs");
            IEnumerable songEnumerable = songCollection as IEnumerable;
            if (songEnumerable == null)
                throw new InvalidOperationException("The loaded songbook has no enumerable Items/Songs collection.");

            List<object> songRecords = new List<object>();
            foreach (object song in songEnumerable)
            {
                if (song == null) continue;
                object songTitleValue = GetFirstMember(song, "Text", "Title", "Name");
                string songTitle = Convert.ToString(songTitleValue, CultureInfo.InvariantCulture);
                List<object> verseRecords = ReadSectionRecords(song, songTitle);

                Dictionary<string, object> songRecord = new Dictionary<string, object>();
                songRecord["ID"] = ToJsonScalar(GetFirstMember(song, "ID", "Id", "Number"));
                songRecord["Copyright"] = ToJsonScalar(GetFirstMember(song, "Copyright", "copyright"));
                songRecord["Key"] = ToJsonScalar(GetFirstMember(song, "Key", "Author", "Attribution"));
                songRecord["Guid"] = ToJsonScalar(GetFirstMember(song, "Guid", "GUID"));
                songRecord["Verses"] = verseRecords;
                songRecord["Text"] = ToJsonScalar(songTitleValue);
                songRecords.Add(songRecord);
            }

            Dictionary<string, object> payload = new Dictionary<string, object>();
            payload["Abbreviation"] = ToJsonScalar(GetExactProperty(songBook, "Abbreviation"));
            payload["Songs"] = songRecords;
            payload["IsProtected"] = ToJsonScalar(GetExactProperty(songBook, "IsProtected"));
            payload["Guid"] = ToJsonScalar(GetExactProperty(songBook, "Guid"));
            payload["VersionDate"] = ToJsonScalar(GetExactProperty(songBook, "VersionDate"));
            payload["Language"] = ToJsonScalar(GetExactProperty(songBook, "Language"));
            payload["Text"] = ToJsonScalar(GetExactProperty(songBook, "Text"));

            string json = SerializeJson(payload);
            string outputFullPath = Path.GetFullPath(outputJson);
            string parent = Path.GetDirectoryName(outputFullPath);
            if (!String.IsNullOrEmpty(parent)) Directory.CreateDirectory(parent);
            File.WriteAllText(outputFullPath, json, new UTF8Encoding(false));

            string title = Convert.ToString(payload["Text"], CultureInfo.InvariantCulture);
            return "Loaded '" + title + "' with " + songRecords.Count.ToString(CultureInfo.InvariantCulture) + " songs and extracted section text.";
        }
        finally
        {
            AppDomain.CurrentDomain.AssemblyResolve -= resolver;
        }
    }

    private static Type FindType(Assembly assembly, string fullName, string simpleName)
    {
        Type exact = assembly.GetType(fullName, false, false);
        if (exact != null) return exact;
        Type[] types;
        try { types = assembly.GetTypes(); }
        catch (ReflectionTypeLoadException ex) { types = ex.Types; }
        for (int i = 0; i < types.Length; i++)
        {
            if (types[i] != null && String.Equals(types[i].Name, simpleName, StringComparison.Ordinal))
                return types[i];
        }
        return null;
    }

    private static MethodInfo FindFromFileMethod(Type loaderType)
    {
        const BindingFlags flags = BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Static;
        MethodInfo[] methods = loaderType.GetMethods(flags);
        for (int i = 0; i < methods.Length; i++)
        {
            MethodInfo method = methods[i];
            if (!String.Equals(method.Name, "FromFile", StringComparison.Ordinal) ||
                !method.IsGenericMethodDefinition) continue;
            ParameterInfo[] parameters = method.GetParameters();
            if (parameters.Length == 2 &&
                parameters[0].ParameterType == typeof(string) &&
                parameters[1].ParameterType == typeof(bool))
                return method;
        }
        return null;
    }

    private static object GetExactProperty(object instance, string propertyName)
    {
        return GetExactMember(instance, propertyName);
    }

    private static object GetFirstMember(object instance, params string[] names)
    {
        for (int i = 0; i < names.Length; i++)
        {
            MemberInfo member = FindExactMember(instance, names[i]);
            if (member == null) continue;
            return ReadMember(instance, member);
        }
        return null;
    }

    private static MemberInfo FindExactMember(object instance, string memberName)
    {
        if (instance == null) return null;
        const BindingFlags flags = BindingFlags.Instance | BindingFlags.Public |
                                   BindingFlags.NonPublic | BindingFlags.DeclaredOnly;
        for (Type current = instance.GetType(); current != null; current = current.BaseType)
        {
            PropertyInfo[] properties = current.GetProperties(flags);
            for (int i = 0; i < properties.Length; i++)
            {
                PropertyInfo property = properties[i];
                if (!String.Equals(property.Name, memberName, StringComparison.Ordinal)) continue;
                if (property.GetIndexParameters().Length != 0) continue;
                if (property.GetGetMethod(true) == null) continue;
                return property;
            }
            FieldInfo[] fields = current.GetFields(flags);
            for (int i = 0; i < fields.Length; i++)
            {
                if (String.Equals(fields[i].Name, memberName, StringComparison.Ordinal))
                    return fields[i];
            }
        }
        return null;
    }

    private static object GetExactMember(object instance, string memberName)
    {
        MemberInfo member = FindExactMember(instance, memberName);
        return member == null ? null : ReadMember(instance, member);
    }

    private static object ReadMember(object instance, MemberInfo member)
    {
        try
        {
            PropertyInfo property = member as PropertyInfo;
            if (property != null) return property.GetGetMethod(true).Invoke(instance, null);
            FieldInfo field = member as FieldInfo;
            if (field != null) return field.GetValue(instance);
            return null;
        }
        catch (TargetInvocationException ex)
        {
            Exception cause = ex.InnerException ?? ex;
            throw new InvalidOperationException("Could not read VideoPsalm member '" + member.Name + "': " + cause.Message, cause);
        }
    }

    private static List<object> ReadSectionRecords(object song, string songTitle)
    {
        string[] preferredNames = new string[] { "Verses", "Items", "Sections", "Stanzas", "Blocks" };
        List<object> selectedItems = null;
        string selectedName = null;
        int selectedScore = -1;

        // Try likely serialized/runtime names first. In VideoPsalm's object model,
        // the JSON member name (Verses) may be backed by a differently named CLR
        // collection (commonly Items), so do not assume the serialized name maps
        // directly to a CLR property.
        for (int i = 0; i < preferredNames.Length; i++)
        {
            object value = GetExactMember(song, preferredNames[i]);
            List<object> items = MaterializeEnumerable(value);
            if (items == null) continue;
            int score = CountTextBearingItems(items);
            if (score > selectedScore)
            {
                selectedItems = items;
                selectedName = preferredNames[i];
                selectedScore = score;
            }
            if (score > 0) break;
        }

        // If conventional names do not identify the section collection, inspect
        // enumerable CLR properties/fields and select the collection whose items
        // expose a text member. This stays entirely inside reflection; PowerShell
        // never receives VideoPsalm objects.
        if (selectedScore <= 0)
        {
            List<CollectionCandidate> candidates = FindEnumerableMembers(song);
            for (int i = 0; i < candidates.Count; i++)
            {
                int score = CountTextBearingItems(candidates[i].Items);
                if (score > selectedScore)
                {
                    selectedItems = candidates[i].Items;
                    selectedName = candidates[i].Name;
                    selectedScore = score;
                }
            }
        }

        if (selectedItems == null || selectedScore <= 0)
        {
            throw new InvalidOperationException(
                "Could not locate a verse/section collection with text for song '" + songTitle +
                "'. Runtime song type: " + song.GetType().FullName +
                ". Available members: " + DescribeMembers(song) +
                ". Enumerable candidates: " + DescribeEnumerableMembers(song) + ".");
        }

        List<object> records = new List<object>();
        for (int i = 0; i < selectedItems.Count; i++)
        {
            object section = selectedItems[i];
            if (section == null) continue;
            object sectionText = GetFirstMember(section, "Text", "text", "Content", "Lyrics", "Body");
            if (sectionText == null && section is string) sectionText = section;

            Dictionary<string, object> record = new Dictionary<string, object>();
            record["ID"] = ToJsonScalar(GetFirstMember(section, "ID", "Id", "Number"));
            record["Tag"] = ToJsonScalar(GetFirstMember(section, "Tag", "tag", "Type"));
            record["Text"] = ToJsonScalar(sectionText);
            records.Add(record);
        }
        return records;
    }

    private static List<object> MaterializeEnumerable(object value)
    {
        if (value == null || value is string || value is IDictionary) return null;
        IEnumerable enumerable = value as IEnumerable;
        if (enumerable == null) return null;
        List<object> items = new List<object>();
        foreach (object item in enumerable) items.Add(item);
        return items;
    }

    private static int CountTextBearingItems(List<object> items)
    {
        if (items == null) return 0;
        int score = 0;
        for (int i = 0; i < items.Count; i++)
        {
            object item = items[i];
            if (item is string) { score++; continue; }
            if (item != null && FindExactMember(item, "Text") != null) score++;
            else if (item != null && FindExactMember(item, "text") != null) score++;
            else if (item != null && FindExactMember(item, "Content") != null) score++;
            else if (item != null && FindExactMember(item, "Lyrics") != null) score++;
        }
        return score;
    }

    private sealed class CollectionCandidate
    {
        public string Name;
        public List<object> Items;
    }

    private static List<CollectionCandidate> FindEnumerableMembers(object instance)
    {
        List<CollectionCandidate> result = new List<CollectionCandidate>();
        if (instance == null) return result;
        const BindingFlags flags = BindingFlags.Instance | BindingFlags.Public |
                                   BindingFlags.NonPublic | BindingFlags.DeclaredOnly;
        for (Type current = instance.GetType(); current != null; current = current.BaseType)
        {
            PropertyInfo[] properties = current.GetProperties(flags);
            for (int i = 0; i < properties.Length; i++)
            {
                PropertyInfo property = properties[i];
                if (property.GetIndexParameters().Length != 0 || property.GetGetMethod(true) == null) continue;
                try
                {
                    List<object> items = MaterializeEnumerable(property.GetGetMethod(true).Invoke(instance, null));
                    if (items != null && items.Count > 0)
                        result.Add(new CollectionCandidate { Name = property.Name, Items = items });
                }
                catch { /* Ignore unrelated/unsupported getters during discovery. */ }
            }
            FieldInfo[] fields = current.GetFields(flags);
            for (int i = 0; i < fields.Length; i++)
            {
                try
                {
                    List<object> items = MaterializeEnumerable(fields[i].GetValue(instance));
                    if (items != null && items.Count > 0)
                        result.Add(new CollectionCandidate { Name = fields[i].Name, Items = items });
                }
                catch { /* Ignore unrelated fields during discovery. */ }
            }
        }
        return result;
    }

    private static string DescribeMembers(object instance)
    {
        List<string> names = new List<string>();
        if (instance == null) return "<null>";
        const BindingFlags flags = BindingFlags.Instance | BindingFlags.Public |
                                   BindingFlags.NonPublic | BindingFlags.DeclaredOnly;
        for (Type current = instance.GetType(); current != null; current = current.BaseType)
        {
            PropertyInfo[] properties = current.GetProperties(flags);
            for (int i = 0; i < properties.Length; i++) names.Add(properties[i].Name + ":property");
            FieldInfo[] fields = current.GetFields(flags);
            for (int i = 0; i < fields.Length; i++) names.Add(fields[i].Name + ":field");
        }
        return String.Join(", ", names.ToArray());
    }

    private static string DescribeEnumerableMembers(object instance)
    {
        List<CollectionCandidate> candidates = FindEnumerableMembers(instance);
        List<string> descriptions = new List<string>();
        for (int i = 0; i < candidates.Count; i++)
            descriptions.Add(candidates[i].Name + " (items=" + candidates[i].Items.Count.ToString(CultureInfo.InvariantCulture) +
                ", text-items=" + CountTextBearingItems(candidates[i].Items).ToString(CultureInfo.InvariantCulture) + ")");
        return descriptions.Count == 0 ? "<none>" : String.Join("; ", descriptions.ToArray());
    }

    private static object ToJsonScalar(object value)
    {
        if (value == null) return null;
        if (value is string || value is bool || value is byte || value is sbyte ||
            value is short || value is ushort || value is int || value is uint ||
            value is long || value is ulong || value is float || value is double ||
            value is decimal)
            return value;
        if (value is DateTime)
            return ((DateTime)value).ToString("yyyyMMddHHmmss", CultureInfo.InvariantCulture);
        if (value is DateTimeOffset)
            return ((DateTimeOffset)value).ToString("yyyyMMddHHmmss", CultureInfo.InvariantCulture);
        if (value is Guid) return value.ToString();
        Type type = value.GetType();
        if (type.IsEnum) return Convert.ToInt32(value, CultureInfo.InvariantCulture);
        return Convert.ToString(value, CultureInfo.InvariantCulture);
    }

    // Minimal JSON writer for the plain dictionaries, lists and scalar values
    // emitted above. This avoids requiring System.Web.Extensions/Newtonsoft.
    private static string SerializeJson(object value)
    {
        StringBuilder output = new StringBuilder();
        WriteJsonValue(output, value);
        return output.ToString();
    }

    private static void WriteJsonValue(StringBuilder output, object value)
    {
        if (value == null) { output.Append("null"); return; }
        string text = value as string;
        if (text != null) { WriteJsonString(output, text); return; }
        if (value is bool) { output.Append((bool)value ? "true" : "false"); return; }

        IDictionary dictionary = value as IDictionary;
        if (dictionary != null)
        {
            output.Append('{');
            bool first = true;
            foreach (DictionaryEntry entry in dictionary)
            {
                if (!first) output.Append(',');
                first = false;
                WriteJsonString(output, Convert.ToString(entry.Key, CultureInfo.InvariantCulture));
                output.Append(':');
                WriteJsonValue(output, entry.Value);
            }
            output.Append('}');
            return;
        }

        IEnumerable enumerable = value as IEnumerable;
        if (enumerable != null)
        {
            output.Append('[');
            bool first = true;
            foreach (object item in enumerable)
            {
                if (!first) output.Append(',');
                first = false;
                WriteJsonValue(output, item);
            }
            output.Append(']');
            return;
        }

        IFormattable formattable = value as IFormattable;
        if (formattable != null)
        {
            output.Append(formattable.ToString(null, CultureInfo.InvariantCulture));
            return;
        }
        WriteJsonString(output, Convert.ToString(value, CultureInfo.InvariantCulture));
    }

    private static void WriteJsonString(StringBuilder output, string value)
    {
        output.Append('"');
        for (int i = 0; i < value.Length; i++)
        {
            char c = value[i];
            switch (c)
            {
                case '"': output.Append("\\\""); break;
                case '\\': output.Append("\\\\"); break;
                case '\b': output.Append("\\b"); break;
                case '\f': output.Append("\\f"); break;
                case '\n': output.Append("\\n"); break;
                case '\r': output.Append("\\r"); break;
                case '\t': output.Append("\\t"); break;
                default:
                    if (c < 0x20)
                        output.Append("\\u").Append(((int)c).ToString("x4", CultureInfo.InvariantCulture));
                    else
                        output.Append(c);
                    break;
            }
        }
        output.Append('"');
    }
}
'@
}

$message = [OpenVerseVideoPsalmBridgeV4]::ExportSongBook(
    $videoPsalmExePath,
    $inputVpcPath,
    $outputPath
)
Write-Output $message
