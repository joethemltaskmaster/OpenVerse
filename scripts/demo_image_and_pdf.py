"""Import an image or PDF (both modes) and print resulting block types."""
import sys
from pathlib import Path

from content import import_content_file, build_draft


def main():
    path = Path(sys.argv[1])
    mode = sys.argv[2] if len(sys.argv) > 2 else "text"
    item = import_content_file(str(path),
                               pdf_mode=mode if path.suffix == ".pdf" else "text")
    print(f"kind={item.kind} blocks={len(item.blocks)}")
    for b in item.blocks:
        print(f"  {b.kind}: {b.image_path or b.text[:60]}")
    if item.kind == "text" or mode == "text":
        draft = build_draft(item)
        print(f"Draft: {len(draft.slides)} slide(s)")


if __name__ == "__main__":
    main()