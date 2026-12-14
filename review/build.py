"""Build a local, self-contained review page. Never publish the generated HTML."""

import base64
import json
import os
import tempfile
from pathlib import Path

from providers import model_options
from records import CACHE, load_games

HERE = Path(__file__).resolve().parent
OUTPUT = CACHE.parent / "mjcap-review-table.html"


def render(games, models, script):
    page = (HERE / "index.tpl").read_text(encoding="utf-8")
    css = (HERE / "viewer.css").read_text(encoding="utf-8")
    license_text = (HERE / "node_modules/three/LICENSE").read_text(encoding="utf-8")
    data = json.dumps(games, separators=(",", ":"), ensure_ascii=False).replace(
        "<", "\\u003c"
    )
    page = page.replace(
        "CLI_OPTIONS", json.dumps(model_options()).replace("<", "\\u003c")
    )
    page = page.replace("VIEWER_CSS", css)
    page = page.replace("TILE_LIBRARY", base64.b64encode(models).decode("ascii"))
    page = page.replace("BUNDLED_CODE", script.replace("</script", "<\\/script"))
    page = page.replace("RECORD_DATA", data)
    return page + "\n<!-- Three.js\n" + license_text + "\n-->\n"


def main():
    os.umask(0o077)
    models = CACHE / "tiles-v4.glb.gz"
    if not models.is_file():
        raise SystemExit(
            "Run python3 pack_tiles.py <mahjong_34_glb_v4 directory> first"
        )
    games = load_games()
    if not games:
        raise SystemExit("No four-player games with board snapshots in data/games")
    page = render(
        games, models.read_bytes(), (CACHE / "bundled.js").read_text(encoding="utf-8")
    )
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=OUTPUT.parent, delete=False
    ) as f:
        f.write(page)
    Path(f.name).replace(OUTPUT)
    print("Built .cache/mjcap-review-table.html (private)")


if __name__ == "__main__":
    main()
