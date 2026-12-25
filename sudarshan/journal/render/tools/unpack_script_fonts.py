"""Make the two script fonts kept in fonts/ from the packages the app's pages already carry.

``@fontsource/noto-sans-gujarati`` and ``@fontsource/noto-sans-devanagari`` (SIL OFL 1.1) hold
Google's Noto fonts cut to one script, with the tables that join its letters. The ``.woff`` is
the same font packed; unpacked to TTF, FreeType opens it. Nothing is downloaded and nothing in
the font is changed; each package's LICENSE is kept beside the result.

Run: uv run python sudarshan/journal/render/tools/unpack_script_fonts.py frontend/node_modules <out dir>
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

from fontTools.ttLib import TTFont

SCRIPTS = {"gujarati": "Gujarati", "devanagari": "Devanagari"}


def unpack(modules: Path, script: str, out_dir: Path) -> Path:
    package = modules / "@fontsource" / f"noto-sans-{script}"
    font = TTFont(package / "files" / f"noto-sans-{script}-{script}-400-normal.woff")
    font.flavor = None
    path = out_dir / f"NotoSans{SCRIPTS[script]}-Regular.ttf"
    font.save(path)
    shutil.copyfile(package / "LICENSE", out_dir / f"OFL-NotoSans{SCRIPTS[script]}.txt")
    return path


def main() -> None:
    modules, out_dir = Path(sys.argv[1]), Path(sys.argv[2])
    for script in SCRIPTS:
        print(unpack(modules, script, out_dir))


if __name__ == "__main__":
    main()
