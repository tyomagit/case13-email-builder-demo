#!/usr/bin/env python3
"""Generate and verify the GitVerse QR code for case 13 defense materials.

Requires: python3 -m pip install --user qrcode pillow zxing-cpp
Outputs:
  docs/defense/qr-gitverse.png  (1184x1184, black on white, quiet zone 4 modules)
  docs/defense/qr-gitverse.svg  (same matrix, vector, black on white)

The URL is the GitVerse repository, NOT GitHub and NOT localhost.
"""
from pathlib import Path

import qrcode
import zxingcpp
from PIL import Image

URL = "https://gitverse.ru/tyomakod/local-prototype"
REPO = Path(__file__).resolve().parent.parent
OUT_PNG = REPO / "docs" / "defense" / "qr-gitverse.png"
OUT_SVG = REPO / "docs" / "defense" / "qr-gitverse.svg"
BOX = 32          # px per module in PNG -> 37 * 32 = 1184
BORDER = 4        # quiet zone in modules


def main() -> None:
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=BOX,
        border=BORDER,
    )
    qr.add_data(URL)
    qr.make(fit=True)
    matrix = qr.get_matrix()          # includes border
    n = len(matrix)
    size = n * BOX
    img = Image.new("RGB", (size, size), "white")
    px = img.load()
    for y, row in enumerate(matrix):
        for x, dark in enumerate(row):
            if dark:
                for dy in range(BOX):
                    for dx in range(BOX):
                        px[x * BOX + dx, y * BOX + dy] = (0, 0, 0)
    OUT_PNG.parent.mkdir(parents=True, exist_ok=True)
    img.save(OUT_PNG, "PNG", optimize=True)

    # SVG from the very same matrix (white background, black modules).
    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{n}" height="{n}" viewBox="0 0 {n} {n}" shape-rendering="crispEdges">',
        f'  <title>QR: {URL}</title>',
        f'  <rect width="{n}" height="{n}" fill="#ffffff"/>',
        '  <path fill="#000000" d="',
    ]
    d = []
    for y, row in enumerate(matrix):
        x = 0
        while x < len(row):
            if row[x]:
                x0 = x
                while x < len(row) and row[x]:
                    x += 1
                d.append(f"M{x0},{y}h{x - x0}v1h-{x - x0}z")
            else:
                x += 1
    parts.append("    " + " ".join(d))
    parts.append('  "/>')
    parts.append("</svg>")
    OUT_SVG.write_text("\n".join(parts) + "\n", encoding="utf-8")

    # Verify decoding from the PNG, a downscaled copy and a grayscale copy.
    checks = []
    for label, im in [
        ("png-full", img),
        ("png-300px", img.resize((300, 300), Image.LANCZOS)),
        ("png-grayscale", img.convert("L")),
    ]:
        res = zxingcpp.read_barcodes(im)
        text = res[0].text if res else None
        fmt = str(res[0].format) if res else None
        checks.append((label, text, fmt))
        assert text == URL, f"QR decode failed for {label}: {text!r}"
    print(f"URL: {URL}")
    print(f"modules: {n}x{n}, PNG: {size}x{size}, box={BOX}px, border={BORDER} modules (quiet zone)")
    for label, text, fmt in checks:
        print(f"decode {label}: OK {fmt} -> {text}")
    print(f"wrote {OUT_PNG.relative_to(REPO)} ({OUT_PNG.stat().st_size} bytes)")
    print(f"wrote {OUT_SVG.relative_to(REPO)} ({OUT_SVG.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
