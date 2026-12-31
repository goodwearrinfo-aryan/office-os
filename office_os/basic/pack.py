"""Pack and site generators for Basic Office."""

from __future__ import annotations

import json
import zipfile
from datetime import datetime
from pathlib import Path


def one_file(source: Path, dest: Path) -> Path:
    """Create office.pyz from source folder at dest."""
    dest.mkdir(parents=True, exist_ok=True)
    pyz = dest / "office.pyz"

    # Collect source files: .py, .html, .js, LICENSE — no caches, no hidden
    allowed_suffixes = {".py", ".html", ".js"}
    allowed_names = {"LICENSE"}
    files: list[Path] = []
    for entry in sorted(source.iterdir()):
        if not entry.is_file():
            continue
        if entry.name.startswith("."):
            continue
        if "__pycache__" in entry.parts:
            continue
        if entry.suffix in allowed_suffixes or entry.name in allowed_names:
            files.append(entry)

    # Root __main__.py that boots the office_basic package
    main_py = "import sys\nfrom office_basic import __main__\nsys.exit(__main__.main())\n"

    # Fixed timestamp for reproducibility
    fixed_time = datetime(2025, 1, 1, 0, 0)
    fixed_ts = (fixed_time.year, fixed_time.month, fixed_time.day,
                fixed_time.hour, fixed_time.minute, fixed_time.second)

    with zipfile.ZipFile(pyz, "w", zipfile.ZIP_DEFLATED) as zf:
        # Write root __main__.py
        info = zipfile.ZipInfo("__main__.py", date_time=fixed_ts)
        info.compress_type = zipfile.ZIP_DEFLATED
        zf.writestr(info, main_py)

        # Write source files under office_basic/
        for f in files:
            arcname = f"office_basic/{f.name}"
            info = zipfile.ZipInfo(arcname, date_time=fixed_ts)
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, f.read_bytes())

    return pyz


def site(source: Path, dest: Path, boards: list[dict]) -> Path:
    """Create a plain web host folder for Basic Office.

    Args:
        source: source folder containing page.html, view.js, draw.js
        dest: destination folder path
        boards: list of board dicts; must not be empty

    Returns:
        Path to the created dest folder

    Raises:
        ValueError: if boards is empty
    """
    if not boards:
        raise ValueError("boards must not be empty")

    dest.mkdir(parents=True, exist_ok=True)

    # Generate frames.js: window.OFFICE_FRAMES = <boards JSON with < escaped>
    boards_json = json.dumps(boards, ensure_ascii=False)
    escaped = boards_json.replace("<", "\\u003c")
    frames_content = f"window.OFFICE_FRAMES = {escaped};"

    # Read page.html and insert frames.js script before view.js script
    page_html = (source / "page.html").read_text(encoding="utf-8")
    # Insert before the first occurrence of view.js script tag
    frames_script = '<script src="frames.js"></script>'
    if 'src="view.js"' in page_html:
        index_html = page_html.replace('src="view.js"', f'{frames_script} src="view.js"', 1)
    else:
        # Fallback: append before closing body or at end
        index_html = page_html + frames_script

    # Copy view.js and draw.js from source
    view_js = (source / "view.js").read_text(encoding="utf-8")
    draw_js = (source / "draw.js").read_text(encoding="utf-8")

    # Write files
    (dest / "frames.js").write_text(frames_content, encoding="utf-8")
    (dest / "view.js").write_text(view_js, encoding="utf-8")
    (dest / "draw.js").write_text(draw_js, encoding="utf-8")
    (dest / "index.html").write_text(index_html, encoding="utf-8")

    return dest


# Script entry point
if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("Usage: python3 -m office_os.basic.pack <output_dir>", file=sys.stderr)
        sys.exit(1)

    output_dir = Path(sys.argv[1])
    output_dir.mkdir(parents=True, exist_ok=True)

    # This is a simplified version - in practice would need to find source
    # For the test, we'll just demonstrate the structure
    source_dir = output_dir / "sample_board"
    source_dir.mkdir(exist_ok=True)

    # Create a sample board for demonstration
    import json
    sample_board = [
        {
            "title": "Sample office",
            "sample": True,
            "at": 12.0,
            "groups": [
                {
                    "name": "Research",
                    "agents": [
                        {
                            "id": "ada",
                            "name": "Ada",
                            "state": "working",
                            "task": "Compare three hosting prices",
                            "since": 8.0,
                            "lines": ["Reading price page 2 of 3"],
                            "question": "",
                        }
                    ],
                }
            ],
            "handovers": [
                {"from": "ada", "to": "ben", "task": "Hosting prices"}
            ],
            "log": [
                {"at": 11.0, "text": "Ada handed Hosting prices to Ben"}
            ],
        }
    ]

    # Generate office.pyz
    pyz_path = one_file(source_dir, output_dir / "office.pyz")
    print(f"Created: {pyz_path}")

    # Generate site
    site_path = site(source_dir, output_dir / "site", sample_board)
    print(f"Created: {site_path}")

    # Print sizes
    pyz_size = pyz_path.stat().st_size
    site_size = sum((p.stat().st_size for p in Path(site_path).iterdir()), 0)
    print(f"office.pyz size: {pyz_size}")
    print(f"site folder size: {site_size}")
    print(f"Paths: {pyz_path}, {site_path}")
