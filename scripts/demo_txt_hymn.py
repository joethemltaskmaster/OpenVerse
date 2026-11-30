"""Import a TXT hymn, generate draft, edit, approve, and print runtime.

Usage: python -m scripts.demo_txt_hymn path/to/hymn.txt
"""
import sys
from pathlib import Path

from content import import_content_file, build_draft, DraftEditor, ContentLibrary
from content.builder import build_presentation_from_draft


def main():
    src = Path(sys.argv[1])
    item = import_content_file(str(src))
    print(f"Imported: {item.title} ({item.kind}) — {len(item.blocks)} blocks")

    draft = build_draft(item)
    print(f"Draft: {len(draft.slides)} slide(s), profile={draft.profile.name}")
    for i, s in enumerate(draft.slides):
        print(f"  [{i + 1}] {s.body.splitlines()[0]}")

    ed = DraftEditor(draft)
    ed.split(0)  # demonstrate edit
    ed.approve()
    runtime = build_presentation_from_draft(ed.draft)
    print(f"\nApproved runtime: {len(runtime.slides)} slides")

    lib = ContentLibrary()
    lib.save(item)
    lib.save_draft(ed.draft)
    print("Saved to content library.")


if __name__ == "__main__":
    main()