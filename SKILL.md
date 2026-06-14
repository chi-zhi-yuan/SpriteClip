---
name: build-sprite-animation
description: Convert one image containing a regular grid of animation frames into a transparent PNG spritesheet, matching SpriteBrew/TexturePacker-style JSON, a numbered contact sheet, and a QA report. Use when a user provides a multi-frame image or frame grid and wants a sprite animation atlas and coordinates without generating new artwork, installing a pet, or packaging a Codex pet.
---

# Build Sprite Animation

Turn an existing frame-grid image into deterministic runtime assets. Do not use
image generation unless the user separately asks to alter or create artwork.

## Output Contract

Create exactly these user-facing files:

```text
<output-dir>/
  spritesheet.png
  spritesheet.json
  contact-sheet.png
  qa.json
```

- `spritesheet.png`: transparent RGBA atlas with one-pixel spacing.
- `spritesheet.json`: frame coordinates and one animation tag.
- `contact-sheet.png`: checkerboard preview with frame numbers.
- `qa.json`: detected settings, warnings, and validation result.

Do not install, package, or create `pet.json`.

## Input Rules

- Accept one PNG, WebP, or JPEG containing a regular frame grid.
- Read frames left-to-right, then top-to-bottom.
- Determine the column and row count by inspecting the image. Pass them
  explicitly whenever they are visually clear.
- Use `--frame-count` when the last row contains unused cells.
- Ask only when the grid order or intended state name cannot be reasonably
  inferred.
- Infer the state name from the user's description or filename; otherwise use
  `animation`.
- Preserve each subject's position inside its original cell. Do not individually
  center tightly cropped subjects because that can erase intentional movement.

## Workflow

1. Inspect the source image and identify columns, rows, frame count, order, state
   name, and whether the outer background is a removable solid color.
2. Run the bundled builder.
3. Read `qa.json` and visually inspect `contact-sheet.png`.
4. Adjust grid or chroma options and rerun if validation or visual QA fails.
5. Return absolute paths to `spritesheet.png`, `spritesheet.json`, and
   `contact-sheet.png`.

Run:

```bash
python3 "<skill-dir>/scripts/build_sprite_animation.py" \
  --input /absolute/path/to/frame-grid.png \
  --output-dir /absolute/path/to/output \
  --columns 4 \
  --rows 4 \
  --frame-count 16 \
  --state-name burst \
  --direction forward \
  --background auto \
  --force
```

Useful options:

```text
--background auto       Sample the outer corners and remove that color.
--background none       Preserve the source pixels and alpha unchanged.
--background "#00ff00"  Remove an explicit RGB color.
--tolerance 110         Fully remove colors close to the background.
--feather 25            Soften the chroma edge beyond the tolerance.
--spacing 1             Transparent pixels between packed frames.
```

If chroma remains around edges, increase `--tolerance` in small increments. If
subject colors become transparent, reduce it or use an explicit background
color. Start near `50` for subtle photographic backgrounds and near `110` for
bright generated green or magenta backgrounds.

## QA Rules

Reject or rerun when:

- columns, rows, frame count, or row-major order are wrong;
- any intended frame is blank;
- the subject is clipped by a source cell edge;
- background remnants are visible;
- colors or fine details were removed by an overly broad chroma threshold;
- JSON dimensions or frame coordinates do not match the generated atlas;
- the contact sheet shows an unintended jump caused by incorrect source cells.

Warnings about edge contact require visual review; they are not always failures
when an effect intentionally reaches the cell boundary.

## JSON Shape

Generate frame keys as `<state-name>_0.png`, `<state-name>_1.png`, and so on.
Use untrimmed fixed-size frames and include:

- `frame`
- `rotated`
- `trimmed`
- `spriteSourceSize`
- `sourceSize`
- `meta.image`, `meta.format`, `meta.size`, and `meta.scale`
- one `meta.frameTags` entry with name, range, and direction

Keep interaction behavior, FPS, looping, transitions, and click handling outside
this atlas JSON unless the user explicitly requests an additional runtime
configuration format.
