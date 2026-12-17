#!/usr/bin/env python3
"""build_brand.py: cut the logo into the icons the portal and the panel ship.

The source is assets/logo/strike-2048.webp, and nothing else is drawn by hand.
Each front end gets the same three files in its own img/ folder, because the
portal opens from disk and the panel serves only its own static folder:

  mark.png      96 px, 8-bit palette: the mark beside the name (drawn at 24-32 px)
  icon-32.png   the tab icon
  icon-180.png  the home-screen icon, flattened on the logo's blue (iOS paints
                transparent corners black)

Run it after the logo changes, then `pnpm build` to carry portal/img into public/:

    python3 -I tools/build_brand.py

It needs ImageMagick 7 (`magick`), which is why it is not a stage of `pnpm build`:
the build must run with Python alone. Output is deterministic for one ImageMagick
version (metadata and timestamps are stripped); PNG is used throughout because
Python 3.9's mimetypes, which the panel's server uses, does not know .webp.
"""
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCE = os.path.join(ROOT, "assets", "logo", "strike-2048.webp")
TARGETS = (os.path.join(ROOT, "portal", "img"), os.path.join(ROOT, "panel", "static", "img"))

# The field's blue, sampled from the logo (its largest colour cluster).
FIELD = "#2a5692"
PLAIN = ["-strip", "-define", "png:exclude-chunks=date,time"]

RENDITIONS = {
    "mark.png": ["-filter", "Lanczos", "-resize", "96x96", *PLAIN, "-colors", "255", "PNG8:{out}"],
    "icon-32.png": ["-filter", "Lanczos", "-resize", "32x32", "-unsharp", "0x0.6+0.6+0", *PLAIN, "{out}"],
    "icon-180.png": ["-filter", "Lanczos", "-resize", "180x180", "-background", FIELD, "-flatten",
                     *PLAIN, "-colors", "255", "PNG8:{out}"],
}


def main() -> int:
    magick = shutil.which("magick")
    if not magick:
        print("build_brand: ImageMagick 7 (`magick`) is not on PATH", file=sys.stderr)
        return 2
    if not os.path.isfile(SOURCE):
        print(f"build_brand: no logo at {os.path.relpath(SOURCE, ROOT)}", file=sys.stderr)
        return 2
    first = TARGETS[0]
    os.makedirs(first, exist_ok=True)
    for name, args in RENDITIONS.items():
        out = os.path.join(first, name)
        subprocess.run([magick, SOURCE, *[a.format(out=out) for a in args]], check=True)
        for other in TARGETS[1:]:
            os.makedirs(other, exist_ok=True)
            shutil.copyfile(out, os.path.join(other, name))
        print(f"{name}: {os.path.getsize(out):,} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
