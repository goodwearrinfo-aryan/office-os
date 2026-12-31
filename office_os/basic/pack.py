"""Create a runnable .pyz and a static site for Basic Office."""
import json
import sys
import zipfile
from pathlib import Path


def _collect_files(source: Path) -> list[Path]:
    """Return sorted .py, .html, .js, LICENSE files under source, no hidden or cache."""
    allowed = {".py", ".html", ".js"}
    files = []
    for p in source.rglob("*"):
        if p.is_file() and not any(part.startswith(".") or part == "__pycache__" for part in p.parts):
            if p.suffix in allowed or p.name == "LICENSE":
                files.append(p)
    files.sort(key=lambda x: x.relative_to(source).as_posix())
    return files


def _make_main_py() -> bytes:
    """Return __main__.py bytes that delegates to office_basic.__main__.main."""
    return b'import sys\nfrom office_basic.__main__ import main\n\nsys.exit(main())\n'


def one_file(source: Path, dest: Path) -> Path:
    """Create office.pyz with __main__.py and source files under office_basic/."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    files = _collect_files(source)
    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as z:
        # Fixed timestamp for reproducibility
        fixed_time = (1980, 1, 1, 0, 0, 0)
        # Write __main__.py first
        main_info = zipfile.ZipInfo("__main__.py", date_time=fixed_time)
        main_info.compress_type = zipfile.ZIP_DEFLATED
        main_info.external_attr = 0o644 << 16
        z.writestr(main_info, _make_main_py())
        # Write source files under office_basic/
        for filepath in files:
            rel = filepath.relative_to(source).as_posix()
            arcname = f"office_basic/{rel}"
            info = zipfile.ZipInfo(arcname, date_time=fixed_time)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.write(filepath, arcname=arcname)
    return dest


def _escape_html_in_json(obj):
    """Recursively replace '<' with '\\u003c' in all strings."""
    if isinstance(obj, str):
        return obj.replace("<", "\\u003c")
    if isinstance(obj, list):
        return [_escape_html_in_json(x) for x in obj]
    if isinstance(obj, dict):
        return {k: _escape_html_in_json(v) for k, v in obj.items()}
    return obj


def _read_source_file(source: Path, name: str) -> str:
    """Read a file from source folder."""
    return (source / name).read_text(encoding="utf-8")


def site(source: Path, dest: Path, boards: list[dict]) -> Path:
    """Create static site folder with index.html, view.js, draw.js, frames.js."""
    if not boards:
        raise ValueError("boards must not be empty")
    dest.mkdir(parents=True, exist_ok=True)
    # Prepare frames.js
    escaped = _escape_html_in_json(boards)
    frames_content = "window.OFFICE_FRAMES = " + json.dumps(escaped, separators=(",", ":")) + ";"
    (dest / "frames.js").write_text(frames_content, encoding="utf-8")
    # Copy view.js and draw.js
    for name in ("view.js", "draw.js"):
        (dest / name).write_text(_read_source_file(source, name), encoding="utf-8")
    # Build index.html: page.html with script tag for frames.js before view.js
    page_html = _read_source_file(source, "page.html")
    # Insert frames.js script before view.js script
    import re
    # Find the view.js script tag and insert frames.js before it
    new_html = re.sub(
        r'(<script\s+src="view\.js"></script>)',
        r'<script src="frames.js"></script>\n\1',
        page_html
    )
    (dest / "index.html").write_text(new_html, encoding="utf-8")
    return dest


if __name__ == "__main__":
    import time
    from office_os.basic import sample
    out = Path(sys.argv[1])
    pyz = one_file(Path(__file__).parent, out / "office.pyz")
    boards = [sample.board(time.time()) for _ in range(60)]
    site_dir = site(Path(__file__).parent, out / "site", boards)
    print(f"{pyz} {pyz.stat().st_size}")
    print(f"{site_dir} {sum(f.stat().st_size for f in site_dir.iterdir())}")
