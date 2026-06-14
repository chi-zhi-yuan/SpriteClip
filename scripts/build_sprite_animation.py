#!/usr/bin/env python3
"""Build a transparent spritesheet, atlas JSON, contact sheet, and QA report."""

from __future__ import annotations

import argparse
import json
import math
import re
import shutil
from pathlib import Path
from statistics import median

from PIL import Image, ImageDraw, ImageFont


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--columns", required=True, type=int)
    parser.add_argument("--rows", required=True, type=int)
    parser.add_argument("--frame-count", type=int)
    parser.add_argument("--state-name", default="animation")
    parser.add_argument(
        "--direction",
        choices=("forward", "reverse", "pingpong"),
        default="forward",
    )
    parser.add_argument(
        "--background",
        default="auto",
        help='auto, none, or an RGB hex color such as "#00ff00"',
    )
    parser.add_argument("--tolerance", type=float, default=110.0)
    parser.add_argument("--feather", type=float, default=25.0)
    parser.add_argument("--spacing", type=int, default=1)
    parser.add_argument("--force", action="store_true")
    return parser.parse_args()


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.strip().lower()).strip("-")
    return slug or "animation"


def parse_hex_color(value: str) -> tuple[int, int, int]:
    match = re.fullmatch(r"#?([0-9a-fA-F]{6})", value)
    if not match:
        raise ValueError("background must be auto, none, or a six-digit RGB hex color")
    raw = match.group(1)
    return tuple(int(raw[index : index + 2], 16) for index in (0, 2, 4))


def pixels(image: Image.Image):
    getter = getattr(image, "get_flattened_data", None)
    return getter() if getter is not None else image.getdata()


def sample_background(image: Image.Image) -> tuple[int, int, int] | None:
    rgba = image.convert("RGBA")
    width, height = rgba.size
    patch = max(2, min(width, height) // 50)
    samples: list[tuple[int, int, int]] = []
    boxes = (
        (0, 0, patch, patch),
        (width - patch, 0, width, patch),
        (0, height - patch, patch, height),
        (width - patch, height - patch, width, height),
    )
    for box in boxes:
        for red, green, blue, alpha in pixels(rgba.crop(box)):
            if alpha > 16:
                samples.append((red, green, blue))
    if not samples:
        return None
    return tuple(int(median(channel)) for channel in zip(*samples))


def remove_background(
    image: Image.Image,
    background: tuple[int, int, int] | None,
    tolerance: float,
    feather: float,
) -> Image.Image:
    rgba = image.convert("RGBA")
    if background is None:
        return rgba

    outer = tolerance + max(0.0, feather)
    output = []
    br, bg, bb = background
    for red, green, blue, alpha in pixels(rgba):
        distance = math.sqrt((red - br) ** 2 + (green - bg) ** 2 + (blue - bb) ** 2)
        if distance <= tolerance:
            new_alpha = 0
        elif feather > 0 and distance < outer:
            new_alpha = round(alpha * (distance - tolerance) / feather)
        else:
            new_alpha = alpha
        output.append((red, green, blue, new_alpha))
    rgba.putdata(output)
    return rgba


def grid_edges(length: int, count: int) -> list[int]:
    return [round(index * length / count) for index in range(count + 1)]


def checkerboard(size: tuple[int, int], tile: int = 12) -> Image.Image:
    width, height = size
    preview = Image.new("RGB", size, "#d5d8dc")
    draw = ImageDraw.Draw(preview)
    for y in range(0, height, tile):
        for x in range(0, width, tile):
            if (x // tile + y // tile) % 2:
                draw.rectangle((x, y, x + tile - 1, y + tile - 1), fill="#eef0f2")
    return preview


def alpha_bbox(image: Image.Image) -> tuple[int, int, int, int] | None:
    return image.getchannel("A").getbbox()


def build_contact_sheet(
    frames: list[Image.Image],
    output_path: Path,
    columns: int,
    state_name: str,
) -> None:
    cell_width = max(frame.width for frame in frames)
    cell_height = max(frame.height for frame in frames)
    scale = min(1.0, 240 / max(cell_width, cell_height))
    view_width = max(1, round(cell_width * scale))
    view_height = max(1, round(cell_height * scale))
    label_height = 26
    gap = 10
    rows = math.ceil(len(frames) / columns)
    width = columns * view_width + (columns + 1) * gap
    height = rows * (view_height + label_height) + (rows + 1) * gap
    sheet = Image.new("RGB", (width, height), "#242930")
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default()

    for index, frame in enumerate(frames):
        col = index % columns
        row = index // columns
        x = gap + col * (view_width + gap)
        y = gap + row * (view_height + label_height + gap)
        backdrop = checkerboard((view_width, view_height))
        scaled = frame.resize((view_width, view_height), Image.Resampling.NEAREST)
        backdrop.paste(scaled, (0, 0), scaled)
        sheet.paste(backdrop, (x, y))
        label = f"{state_name}_{index}"
        draw.text((x + 4, y + view_height + 7), label, fill="white", font=font)

    sheet.save(output_path)


def main() -> int:
    args = parse_args()
    if args.columns < 1 or args.rows < 1:
        raise SystemExit("columns and rows must be positive")
    capacity = args.columns * args.rows
    frame_count = args.frame_count if args.frame_count is not None else capacity
    if not 1 <= frame_count <= capacity:
        raise SystemExit(f"frame-count must be between 1 and {capacity}")
    if args.spacing < 0:
        raise SystemExit("spacing must be non-negative")
    if args.tolerance < 0 or args.feather < 0:
        raise SystemExit("tolerance and feather must be non-negative")
    if not args.input.is_file():
        raise SystemExit(f"input image not found: {args.input}")

    output_dir = args.output_dir.resolve()
    if output_dir.exists():
        if not args.force:
            raise SystemExit(f"output directory already exists: {output_dir}; pass --force")
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True)

    source = Image.open(args.input)
    source.load()
    state_name = slugify(args.state_name)
    background_value = args.background.strip().lower()
    if background_value == "none":
        background = None
    elif background_value == "auto":
        background = sample_background(source)
    else:
        background = parse_hex_color(args.background.strip())

    processed = remove_background(source, background, args.tolerance, args.feather)
    x_edges = grid_edges(processed.width, args.columns)
    y_edges = grid_edges(processed.height, args.rows)
    cell_width = max(b - a for a, b in zip(x_edges, x_edges[1:]))
    cell_height = max(b - a for a, b in zip(y_edges, y_edges[1:]))

    frames: list[Image.Image] = []
    warnings: list[str] = []
    for index in range(frame_count):
        row, col = divmod(index, args.columns)
        crop = processed.crop(
            (x_edges[col], y_edges[row], x_edges[col + 1], y_edges[row + 1])
        )
        frame = Image.new("RGBA", (cell_width, cell_height), (0, 0, 0, 0))
        frame.paste(crop, (0, 0), crop)
        bbox = alpha_bbox(frame)
        if bbox is None:
            warnings.append(f"frame {index} is blank")
        else:
            left, top, right, bottom = bbox
            if left == 0 or top == 0 or right == frame.width or bottom == frame.height:
                warnings.append(f"frame {index} foreground touches a source cell edge")
        frames.append(frame)

    atlas_columns = min(args.columns, frame_count)
    atlas_rows = math.ceil(frame_count / atlas_columns)
    atlas_width = atlas_columns * cell_width + (atlas_columns - 1) * args.spacing
    atlas_height = atlas_rows * cell_height + (atlas_rows - 1) * args.spacing
    atlas = Image.new("RGBA", (atlas_width, atlas_height), (0, 0, 0, 0))
    atlas_frames: dict[str, dict[str, object]] = {}

    for index, frame in enumerate(frames):
        col = index % atlas_columns
        row = index // atlas_columns
        x = col * (cell_width + args.spacing)
        y = row * (cell_height + args.spacing)
        atlas.alpha_composite(frame, (x, y))
        name = f"{state_name}_{index}.png"
        atlas_frames[name] = {
            "frame": {"x": x, "y": y, "w": cell_width, "h": cell_height},
            "rotated": False,
            "trimmed": False,
            "spriteSourceSize": {
                "x": 0,
                "y": 0,
                "w": cell_width,
                "h": cell_height,
            },
            "sourceSize": {"w": cell_width, "h": cell_height},
        }

    atlas_path = output_dir / "spritesheet.png"
    json_path = output_dir / "spritesheet.json"
    contact_path = output_dir / "contact-sheet.png"
    qa_path = output_dir / "qa.json"
    atlas.save(atlas_path)

    atlas_json = {
        "frames": atlas_frames,
        "meta": {
            "app": "build-sprite-animation",
            "version": "1.0",
            "image": atlas_path.name,
            "format": "RGBA8888",
            "size": {"w": atlas_width, "h": atlas_height},
            "scale": "1",
            "frameTags": [
                {
                    "name": state_name.upper(),
                    "from": 0,
                    "to": frame_count - 1,
                    "direction": args.direction,
                }
            ],
        },
    }
    json_path.write_text(
        json.dumps(atlas_json, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    build_contact_sheet(frames, contact_path, atlas_columns, state_name)

    blank_frames = [warning for warning in warnings if "is blank" in warning]
    qa = {
        "ok": not blank_frames,
        "input": str(args.input.resolve()),
        "stateName": state_name,
        "sourceSize": {"w": source.width, "h": source.height},
        "grid": {
            "columns": args.columns,
            "rows": args.rows,
            "frameCount": frame_count,
            "order": "row-major",
        },
        "frameSize": {"w": cell_width, "h": cell_height},
        "atlasSize": {"w": atlas_width, "h": atlas_height},
        "background": list(background) if background is not None else None,
        "tolerance": args.tolerance,
        "feather": args.feather,
        "warnings": warnings,
    }
    qa_path.write_text(
        json.dumps(qa, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    print(f"spritesheet={atlas_path}")
    print(f"json={json_path}")
    print(f"contact_sheet={contact_path}")
    print(f"qa={qa_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
