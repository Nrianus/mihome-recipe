#!/usr/bin/env python3
"""Render UTF-8 recipe text and send it as an ESC/POS raster receipt."""

from __future__ import annotations

import argparse
import json
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFont


SKILL_DIR = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = SKILL_DIR / "config.json"


def load_config(path: Path) -> dict:
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def yuanti_paths() -> list[Path]:
    paths = [
        Path(
            "/System/Library/AssetsV2/com_apple_MobileAsset_Font8/"
            "4a418d1fa4860652a3241e8ee457806c8557fc64.asset/"
            "AssetData/Yuanti.ttc"
        ),
        Path("/Library/Fonts/Yuanti.ttc"),
        Path.home() / "Library/Fonts/Yuanti.ttc",
        Path("C:/Windows/Fonts/SIMYOU.TTF"),
    ]
    asset_root = Path("/System/Library/AssetsV2/com_apple_MobileAsset_Font8")
    if asset_root.exists():
        paths.extend(sorted(asset_root.glob("*/AssetData/Yuanti.ttc")))
    return paths


def discover_font(explicit: str, bold: bool, base_dir: Path) -> tuple[Path, int]:
    if explicit:
        candidate = Path(explicit).expanduser()
        if not candidate.is_absolute():
            candidate = base_dir / candidate
        candidate = candidate.resolve()
        if not candidate.exists():
            raise FileNotFoundError(f"Configured font not found: {candidate}")
        return candidate, 0

    for candidate in yuanti_paths():
        if candidate.exists():
            return candidate, 2 if bold and candidate.suffix.lower() == ".ttc" else 0

    fallbacks = (
        [
            Path("/System/Library/Fonts/STHeiti Medium.ttc"),
            Path("/System/Library/Fonts/Hiragino Sans GB.ttc"),
        ]
        if bold
        else [
            Path("/System/Library/Fonts/Hiragino Sans GB.ttc"),
            Path("/System/Library/Fonts/STHeiti Light.ttc"),
        ]
    )
    for candidate in fallbacks:
        if candidate.exists():
            return candidate, 0
    raise FileNotFoundError("No usable Chinese font found; install Yuanti/YouYuan or set a font path.")


def text_width(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont) -> int:
    box = draw.textbbox((0, 0), text, font=font)
    return box[2] - box[0]


def unsupported_glyphs(text: str, font: ImageFont.FreeTypeFont) -> list[str]:
    return [
        character
        for character in dict.fromkeys(text)
        if not character.isspace() and font.getmask(character).getbbox() is None
    ]


def wrap_line(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont,
    max_width: int,
) -> list[str]:
    if not text:
        return [""]
    lines: list[str] = []
    current = ""
    for character in text:
        candidate = current + character
        if current and text_width(draw, candidate, font) > max_width:
            lines.append(current.rstrip())
            current = character.lstrip()
        else:
            current = candidate
    lines.append(current.rstrip())
    return lines


def prepare_logo(path: Path, target_height: int, max_width: int) -> Image.Image:
    if target_height <= 0:
        raise ValueError("Logo height must be greater than zero")
    with Image.open(path) as source:
        logo = source.convert("RGBA")
    alpha = logo.getchannel("A")
    meaningful_alpha = alpha.point(lambda value: 255 if value >= 16 else 0)
    content_box = meaningful_alpha.getbbox()
    if content_box is None:
        raise ValueError(f"Logo contains no visible pixels: {path}")
    full_box = (0, 0, logo.width, logo.height)
    if content_box == full_box and alpha.getextrema() == (255, 255):
        rgb = logo.convert("RGB")
        corners = (
            rgb.getpixel((0, 0)),
            rgb.getpixel((logo.width - 1, 0)),
            rgb.getpixel((0, logo.height - 1)),
            rgb.getpixel((logo.width - 1, logo.height - 1)),
        )
        background = tuple(
            round(sum(pixel[channel] for pixel in corners) / len(corners))
            for channel in range(3)
        )
        difference = ImageChops.difference(
            rgb, Image.new("RGB", rgb.size, background)
        ).convert("L")
        color_box = difference.point(
            lambda value: 255 if value >= 40 else 0
        ).getbbox()
        if color_box is not None and color_box != full_box:
            padding = max(4, round(min(logo.size) * 0.02))
            content_box = (
                max(0, color_box[0] - padding),
                max(0, color_box[1] - padding),
                min(logo.width, color_box[2] + padding),
                min(logo.height, color_box[3] + padding),
            )
    logo = logo.crop(content_box)
    scale = min(target_height / logo.height, max_width / logo.width)
    output_size = (
        max(1, round(logo.width * scale)),
        max(1, round(logo.height * scale)),
    )
    logo = logo.resize(output_size, Image.Resampling.LANCZOS)
    white = Image.new("RGBA", logo.size, (255, 255, 255, 255))
    grayscale = Image.alpha_composite(white, logo).convert("L")
    return grayscale.point(lambda pixel: 0 if pixel < 210 else 255, mode="L")


def render_receipt(
    text: str,
    width: int,
    body_font_path: Path,
    title_font_path: Path,
    body_font_index: int,
    title_font_index: int,
    body_font_size: int,
    title_font_size: int,
    logo_path: Path | None,
    logo_height: int,
    logo_gap: int,
) -> Image.Image:
    margin_x = 24
    margin_y = 22
    content_width = width - margin_x * 2
    title_font = ImageFont.truetype(
        str(title_font_path), title_font_size, index=title_font_index
    )
    body_font = ImageFont.truetype(
        str(body_font_path), body_font_size, index=body_font_index
    )
    logo = (
        prepare_logo(logo_path, logo_height, content_width)
        if logo_path is not None
        else None
    )

    measuring = Image.new("L", (width, 32), 255)
    measure_draw = ImageDraw.Draw(measuring)
    source_lines = (
        text.replace("\r\n", "\n").replace("\r", "\n").strip("\n").split("\n")
    )
    first_content = next((index for index, line in enumerate(source_lines) if line.strip()), None)
    title_text = source_lines[first_content] if first_content is not None else ""
    body_text = "\n".join(
        line for index, line in enumerate(source_lines) if index != first_content
    )
    missing = list(
        dict.fromkeys(
            unsupported_glyphs(title_text, title_font)
            + unsupported_glyphs(body_text, body_font)
        )
    )
    if missing:
        rendered = " ".join(repr(character) for character in missing)
        raise ValueError(
            "Configured receipt font is missing glyphs: "
            f"{rendered}. Replace symbols with equivalent supported text in both "
            "the displayed and printed recipe (for example, '℃' -> '度')."
        )

    layout: list[tuple[str, ImageFont.FreeTypeFont, str, int]] = []
    for index, source_line in enumerate(source_lines):
        clean_line = source_line.rstrip()
        if not clean_line:
            layout.append(("", body_font, "left", 18))
            continue
        is_title = index == first_content
        font = title_font if is_title else body_font
        align = "center" if is_title else "left"
        line_gap = 18 if is_title else 10
        for wrapped in wrap_line(measure_draw, clean_line, font, content_width):
            layout.append((wrapped, font, align, line_gap))

    total_height = margin_y * 2
    if logo is not None:
        total_height += logo.height + logo_gap
    for line, font, _, gap in layout:
        if not line:
            total_height += gap
            continue
        box = measure_draw.textbbox((0, 0), line, font=font)
        total_height += box[3] - box[1] + gap

    canvas = Image.new("L", (width, total_height), 255)
    draw = ImageDraw.Draw(canvas)
    y = margin_y
    if logo is not None:
        canvas.paste(logo, ((width - logo.width) // 2, y))
        y += logo.height + logo_gap
    for line, font, align, gap in layout:
        if not line:
            y += gap
            continue
        box = draw.textbbox((0, 0), line, font=font)
        line_width = box[2] - box[0]
        line_height = box[3] - box[1]
        x = (width - line_width) // 2 if align == "center" else margin_x
        draw.text((x, y - box[1]), line, font=font, fill=0)
        y += line_height + gap
    return canvas.point(lambda pixel: 0 if pixel < 170 else 255, mode="1")


def escpos_raster(image: Image.Image) -> bytes:
    width, height = image.size
    width_bytes = (width + 7) // 8
    pixels = image.load()
    data = bytearray()
    for y in range(height):
        for byte_x in range(width_bytes):
            value = 0
            for bit in range(8):
                x = byte_x * 8 + bit
                if x < width and pixels[x, y] == 0:
                    value |= 0x80 >> bit
            data.append(value)
    command = bytes(
        [
            0x1D,
            0x76,
            0x30,
            0x00,
            width_bytes & 0xFF,
            (width_bytes >> 8) & 0xFF,
            height & 0xFF,
            (height >> 8) & 0xFF,
        ]
    )
    return b"\x1b@" + command + bytes(data) + b"\n\n\n\x1dV\x00"


def send_via_cups(payload: bytes, queue: str) -> None:
    with tempfile.NamedTemporaryFile(suffix=".escpos", delete=False) as handle:
        path = Path(handle.name)
        handle.write(payload)
    try:
        subprocess.run(["lp", "-d", queue, "-o", "raw", str(path)], check=True)
    finally:
        path.unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("input", nargs="?", type=Path, help="UTF-8 text; stdin if omitted")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    parser.add_argument("--host")
    parser.add_argument("--port", type=int)
    parser.add_argument("--width", type=int)
    parser.add_argument("--font")
    parser.add_argument("--title-font")
    parser.add_argument("--font-index", type=int)
    parser.add_argument("--title-font-index", type=int)
    parser.add_argument("--logo")
    parser.add_argument("--no-logo", action="store_true")
    parser.add_argument("--logo-height", type=int)
    parser.add_argument("--logo-gap", type=int)
    parser.add_argument("--cups-queue", help="Use this CUPS queue instead of direct TCP")
    parser.add_argument("--output", type=Path, help="Write ESC/POS bytes without printing")
    parser.add_argument("--preview", type=Path, help="Also save a PNG preview")
    args = parser.parse_args()

    config_path = args.config.expanduser().resolve()
    config = load_config(config_path)
    text = args.input.read_text(encoding="utf-8") if args.input else sys.stdin.read()
    if not text.strip():
        raise SystemExit("No receipt text supplied")

    body_path, discovered_body_index = discover_font(
        args.font if args.font is not None else config.get("body_font_path", ""),
        bold=False,
        base_dir=Path.cwd() if args.font is not None else config_path.parent,
    )
    title_path, discovered_title_index = discover_font(
        args.title_font if args.title_font is not None else config.get("title_font_path", ""),
        bold=True,
        base_dir=Path.cwd() if args.title_font is not None else config_path.parent,
    )
    body_index = (
        args.font_index
        if args.font_index is not None
        else discovered_body_index
        if not config.get("body_font_path")
        else int(config.get("body_font_index", 0))
    )
    title_index = (
        args.title_font_index
        if args.title_font_index is not None
        else discovered_title_index
        if not config.get("title_font_path")
        else int(config.get("title_font_index", 0))
    )
    logo_path = None
    if not args.no_logo:
        logo_setting = args.logo if args.logo is not None else config.get("logo_path", "")
        if logo_setting:
            logo_path = Path(logo_setting).expanduser()
            if not logo_path.is_absolute():
                logo_base = Path.cwd() if args.logo is not None else config_path.parent
                logo_path = logo_base / logo_path
            logo_path = logo_path.resolve()
            if not logo_path.exists():
                raise FileNotFoundError(f"Configured logo not found: {logo_path}")
    image = render_receipt(
        text=text,
        width=args.width or int(config.get("paper_width_dots", 576)),
        body_font_path=body_path,
        title_font_path=title_path,
        body_font_index=body_index,
        title_font_index=title_index,
        body_font_size=int(config.get("body_font_size", 30)),
        title_font_size=int(config.get("title_font_size", 42)),
        logo_path=logo_path,
        logo_height=(
            args.logo_height
            if args.logo_height is not None
            else int(config.get("logo_height_dots", 78))
        ),
        logo_gap=(
            args.logo_gap
            if args.logo_gap is not None
            else int(config.get("logo_gap_dots", 10))
        ),
    )
    if args.preview:
        args.preview.parent.mkdir(parents=True, exist_ok=True)
        image.save(args.preview)
    payload = escpos_raster(image)

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_bytes(payload)
        print(
            f"Wrote {len(payload)} bytes ({image.width}x{image.height} dots); "
            f"fonts={body_path.name}/{title_path.name}; "
            f"logo={logo_path.name if logo_path else 'none'}"
        )
        return

    if args.cups_queue:
        send_via_cups(payload, args.cups_queue)
        print(f"Queued {len(payload)} bytes to CUPS queue {args.cups_queue}")
        return

    host = args.host or str(config["printer_host"])
    port = args.port or int(config.get("printer_port", 9100))
    timeout = float(config.get("socket_timeout_seconds", 10))
    with socket.create_connection((host, port), timeout=timeout) as connection:
        connection.sendall(payload)
    print(f"Sent {len(payload)} bytes to {host}:{port}")


if __name__ == "__main__":
    main()
