# Image Processor

A command-line tool to resize, crop, and optimize images based on configurable profiles.

## Features

- **Profile-Based Processing** — Resize, crop, and optimize images through named variant profiles in `profiles.toml`.
- **Format & Size Targets** — Output as PNG/JPEG/WEBP/TIFF/GIF with quality, max file size, and color-space conversion controls.
- **Geometry Toolkit** — Target sizes, max dimensions, aspect ratios, crop anchors, trim, rotation, flip, padding, and background fill.
- **Color & Filters** — Brightness/contrast/saturation/gamma/exposure grading, auto-levels, color presets, sharpening, blur, denoise, vignette, and pixelation.
- **Metadata Control** — EXIF stripping, ICC profile preservation, custom DPI, and embedded key-value metadata.
- **Specialized Modules** — Per-variant Gemini watermark removal and face-anchored crop framing.

---

## Requirements

**Supported platforms: Windows only.** Launchers are Windows `.bat` shims (the Python tooling itself is cross-platform).

- [Python](https://www.python.org/) 3.11–3.13 (in PATH, Direct CLI)
- [Poetry](https://python-poetry.org/) (installed globally)

---

## Installation

### Direct CLI/TUI

Run `setup.bat` from the repo root. It will:
- Copy the `.dist` config templates into live files for you (see table below)
- Create a local virtual environment (`.venv/`)
- Install all runtime dependencies

For development tooling (pytest, ruff), run `setup.bat --dev` instead.

| Template | Live File | Purpose |
|----------|-----------|---------|
| `profiles.dist.toml` | `profiles.toml` | Processing variant definitions (output, geometry, color, filters, metadata, modules). |

---

## Configuration

No `.env` files or environment variables are read — all settings live in `profiles.toml`.

### 1. Variant Profiles (`profiles.toml`)

Edit the `profiles.toml` at the project root. Each variant defines an output target and optionally enables modules with their own parameters:

```toml
[portrait-full]
output = { format = "PNG" }
geometry = { size = [692, 1024] }
modules = { gemini_watermark_remover = {} }

[icon]
output = { format = "PNG", convert = "RGBA", optimize = true }
geometry = { size = [256, 256], crop_mode = "fit", trim = true }
```

### 2. Output (`output`)

Controls how the final file is saved, compressed, and named.

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `format` | string | `JPEG` | Target format: `PNG`, `JPEG`, `WEBP`, `TIFF`, `GIF`. |
| `quality` | int | `85` | Compression quality for JPEG/WEBP (1-100). |
| `size_mb` | float | `null` | Max file size in MB (auto-scales quality). |
| `convert` | string | `null` | Force color space: `RGB`, `RGBA`, `L`. |
| `optimize` | bool | `true` | Apply lossless compression passes. |
| `naming` | string | `"{name}_{profile}"` | Output filename template (`{name}`, `{ext}`, `{width}`, `{date}`). |

### 3. Geometry (`geometry`)

Handles spatial transformations, cropping logic, and canvas bounds.

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `size` | array | `null` | Target pixel dimensions `[width, height]`. |
| `max_dim` | array | `null` | Downscale only if dimensions exceed `[w, h]`. |
| `aspect` | float | `null` | Target aspect ratio (e.g. `1.777` or `"16:9"`). |
| `resample` | string | `lanczos` | Resampling filter: `nearest`, `bilinear`, `bicubic`, `lanczos`. |
| `crop_mode` | string | `center` | Crop anchor: `center`, `top_left`, `entropy`, `fit`, `fill`. |
| `trim` | bool | `false` | Auto-trim solid background or alpha borders. |
| `rotate` | int | `0` | Degrees to rotate (`90`, `180`, `270`, or arbitrary). |
| `flip` | string | `null` | Mirror transformation: `horizontal`, `vertical`, `both`. |
| `padding` | array | `[0,0,0,0]` | Canvas padding `[top, right, bottom, left]` in pixels. |
| `bg_color` | string | `transparent` | Background color for padding/alpha flatten (`"#HEX"`, `"white"`). |

### 4. Color (`color`)

Standard color grading and image corrections.

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `brightness` | float | `1.0` | Brightness multiplier (`0.0` to `2.0+`). |
| `contrast` | float | `1.0` | Contrast factor (`0.0` to `2.0+`). |
| `saturation` | float | `1.0` | Saturation factor (`0.0` = grayscale, `2.0` = hyper). |
| `gamma` | float | `1.0` | Gamma correction value. |
| `exposure` | float | `0.0` | Exposure adjust in EV stops (`-3.0` to `+3.0`). |
| `auto_levels` | bool | `false` | Stretch histogram to utilize full dynamic range. |
| `color_tone` | string | `null` | Color presets: `sepia`, `grayscale`, `invert`, `warm`, `cool`. |

### 5. Filters (`filters`)

Sharpening, blurring, and visual stylistic effects.

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `sharpen` | float | `0.0` | Unsharp mask intensity factor. |
| `blur_gaussian` | float | `0.0` | Gaussian blur radius in pixels. |
| `blur_motion` | array | `null` | Motion blur `[angle, distance]`. |
| `denoise` | float | `0.0` | Noise reduction level. |
| `vignette` | float | `0.0` | Darkens image corners (`0.0` to `1.0`). |
| `pixelate` | int | `0` | Block size for pixelation effect. |

### 6. Metadata (`metadata`)

Controls how metadata and profiles are embedded or scrubbed.

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `strip_exif` | bool | `true` | Strip EXIF metadata (camera, GPS, timestamp). |
| `keep_icc` | bool | `true` | Preserve embedded ICC color profile. |
| `dpi` | int | `null` | Set custom DPI metadata (e.g. `72`, `300`). |
| `inject_meta` | dict | `{}` | Custom metadata key-values to embed. |

### 7. Modules (`modules`)

Optional specialized features enabled per-variant, each carrying its own parameters.

#### `gemini_watermark_remover`

Detect and remove Gemini AI watermarks. Enabled with `modules = { gemini_watermark_remover = {} }`.

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `verbose` | bool | `false` | Print detection details. |

#### `face_detector`

Detect a face and anchor the crop region around it, replacing the default center crop:

```toml
[portrait-small.modules]
gemini_watermark_remover = {}
face_detector = { detector = { scale_factor = 1.15, min_neighbors = 6 }, crop = { vertical_bias = 0.8, horizontal_bias = 0.4, zoom = 2.5 } }
```

**Detector settings (`detector`):**

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `scale_factor` | float | `1.1` | How much the image size is reduced at each scale (e.g. `1.15`). |
| `min_neighbors` | int | `5` | How many neighbor rectangles each candidate needs to retain it (e.g. `6`). |
| `min_size` | array | `[30, 30]` | Minimum possible object size. |

**Crop/framing settings (`crop`):**

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `vertical_bias` | float | `0.85` | Vertical anchor on face: `0.5` = eyes, `0.85` = chin area, `1.0` = chin (legacy `center_bias` also accepted). |
| `horizontal_bias` | float | `0.5` | Horizontal anchor on face: `0.5` = middle, `0.4` = slightly left. |
| `zoom` | float | `1.0` | Closer crop zoom level (higher = closer, e.g. `2.5` = tight close-up). |

---

## Usage

### Launcher

`run.bat` with no args (or `run.bat help`) shows the full usage. Run commands in the local virtual environment with `run.bat <command>`:

```powershell
.\run.bat profile in.png -p icon -d out
.\run.bat profile in.png -p portrait-full -n profile_pic
```

`profile` is the run-system alias for the `cli profile` command — `run.bat profile icon in.png -d out` and `run.bat cli profile icon in.png -d out` are equivalent.

---

## CLI Reference

### Top-Level Commands

| Command | Description |
|---------|-------------|
| `profile <source> -p <profile> [-d <dest>] [-n <name>]` | Process an image with a variant from `profiles.toml` (`-d` defaults to the current directory; `-n` sets a custom output name stem). |

Global flags: `-v/--verbose` enables DEBUG logging.
