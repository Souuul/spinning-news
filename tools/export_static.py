#!/usr/bin/env python3
"""Export the front end as a static copy for another web host (e.g. your own homepage).

The copy contains only the files the browser needs. Its index.html is changed in two ways:
  * <meta name="spinning-news-static"> tells app.js there is no server.py, so it makes no /api calls;
  * the live stories are loaded from the GitHub Pages demo (--data-url), so the copy shows the
    hourly Wikipedia updates without being redeployed.

    python tools/export_static.py OUT_DIR [--data-url URL]

OUT_DIR must not exist yet or be empty, so nothing of an older copy is left behind.
"""
import argparse
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILES = ["index.html", "app.js", "audio.js", "flags.js", "countries-data.js",
         "countries.geojson", "news-data.js", "styles.css", "LICENSE"]
DEFAULT_DATA_URL = "https://souuul.github.io/spinning-news/data/live-news.js"
STATIC_META = '<meta name="spinning-news-static" content="true">'


def export(out: Path, data_url: str) -> None:
    if out.exists() and any(out.iterdir()):
        sys.exit(f"{out} is not empty: move the old copy away first")
    if ROOT == out.resolve() or ROOT in out.resolve().parents:
        sys.exit("OUT_DIR must be outside the project folder")
    out.mkdir(parents=True, exist_ok=True)

    for name in FILES:
        shutil.copy2(ROOT / name, out / name)

    html = (ROOT / "index.html").read_text(encoding="utf-8")
    html, n_meta = re.subn(r'(<meta charset="UTF-8">)', r"\1\n  " + STATIC_META, html, count=1)
    html, n_data = re.subn(r'<script src="data/live-news\.js[^"]*"></script>',
                           f'<script src="{data_url}"></script>', html, count=1)
    if n_meta != 1 or n_data != 1:
        sys.exit("index.html changed shape: could not place the static marker or the data script")
    (out / "index.html").write_text(html, encoding="utf-8", newline="\n")
    print(f"exported {len(FILES)} files to {out} (live stories from {data_url})")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("out", type=Path)
    ap.add_argument("--data-url", default=DEFAULT_DATA_URL)
    args = ap.parse_args()
    export(args.out, args.data_url)
