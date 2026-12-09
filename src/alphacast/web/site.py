"""Export the dashboard as a static site (GitHub Pages): the front end plus its data files."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from alphacast.config import Settings
from alphacast.web import bundle

STATIC = Path(__file__).parent / "static"


def _dump(obj, path: Path) -> None:
    path.write_text(json.dumps(obj, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")


def build_site(out: Path, settings: Settings | None = None) -> Path:
    """Write index.html, its assets, data.json and knowledge.json into ``out``."""
    out.mkdir(parents=True, exist_ok=True)
    for f in STATIC.iterdir():
        if f.is_file():
            shutil.copy2(f, out / f.name)
    _dump(bundle.build(settings, live=False), out / "data.json")
    _dump(bundle.knowledge(settings), out / "knowledge.json")
    (out / ".nojekyll").write_text("", encoding="utf-8")  # serve files as they are, no Jekyll pass
    return out
