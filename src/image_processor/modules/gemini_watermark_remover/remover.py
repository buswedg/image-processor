import logging
import struct
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image

from image_processor.modules.interfaces import BaseModule

logger = logging.getLogger(__name__)

ASSETS_DIR = Path(__file__).resolve().parent / "assets"
_ALPHA_MAPS = {}


def load_png_alpha_map(size: int) -> list[list[float]]:
    """Load standard alpha map from PNG asset."""
    bg_path = ASSETS_DIR / f"bg_{size}.png"
    if not bg_path.exists():
        raise FileNotFoundError(f"Alpha map file not found: {bg_path}")
    bg_img = Image.open(bg_path).convert("L")
    w, h = bg_img.size
    pixels = bg_img.load()
    return [[pixels[x, y] / 255.0 for x in range(w)] for y in range(h)]


def load_bin_alpha_map(name: str, size: int = 96) -> list[list[float]]:
    """Load alpha map from binary float32 asset."""
    bin_path = ASSETS_DIR / f"bg_{size}_{name}.bin"
    if not bin_path.exists():
        raise FileNotFoundError(f"Binary alpha map file not found: {bin_path}")
    with open(bin_path, "rb") as f:
        data = f.read()
    num_floats = len(data) // 4
    floats = struct.unpack(f"<{num_floats}f", data)
    # Convert flat list to 2D list
    return [list(floats[i * size : (i + 1) * size]) for i in range(size)]


def get_alpha_map(name: str, size: int) -> list[list[float]]:
    """Get cached alpha map by name/size."""
    key = (name, size)
    if key not in _ALPHA_MAPS:
        if name in ("outline_light", "outline_dark", "20260520"):
            _ALPHA_MAPS[key] = load_bin_alpha_map(name, size)
        else:
            _ALPHA_MAPS[key] = load_png_alpha_map(size)
    return _ALPHA_MAPS[key]


def mean_variance(patch: list[float]) -> tuple[float, float]:
    """Calculate mean and standard deviation of a patch."""
    n = len(patch)
    if n == 0:
        return 0.0, 0.0
    mean = sum(patch) / n
    var = sum((x - mean) ** 2 for x in patch) / n
    return mean, var**0.5


def ncc(patch: list[float], template: list[float]) -> float:
    """Calculate Normalized Cross-Correlation (NCC) between patch and template."""
    n = len(patch)
    mean1, std1 = mean_variance(patch)
    mean2, std2 = mean_variance(template)
    if std1 < 1e-5 or std2 < 1e-5:
        return 0.0
    cov = sum((patch[i] - mean1) * (template[i] - mean2) for i in range(n)) / n
    return cov / (std1 * std2)


def find_best_watermark_alignment(img_gray: Any, verbose: bool = False) -> dict[str, Any] | None:
    """
    Scans the bottom-right corner of the image to find the best matching watermark
    template, base size, and alignment at standard unscaled dimensions.
    """
    w, h = img_gray.size
    img_gray_pixels = img_gray.load()

    # Pre-load candidates to evaluate based on image dimensions
    candidates = []
    if w > 1024 and h > 1024:
        std_96 = get_alpha_map("standard", 96)
        new_96 = get_alpha_map("20260520", 96)
        out_light = get_alpha_map("outline_light", 96)
        out_dark = get_alpha_map("outline_dark", 96)

        for margin in [64, 192]:
            candidates.append((96, margin, margin, "standard_96", std_96))
            candidates.append((96, margin, margin, "20260520_96", new_96))
            candidates.append((96, margin, margin, "outline_light_96", out_light))
            candidates.append((96, margin, margin, "outline_dark_96", out_dark))
    else:
        std_48 = get_alpha_map("standard", 48)
        candidates.extend((48, margin, margin, "standard_48", std_48) for margin in [32, 96])

    best_score = -1.0
    best_alignment = None

    # Scan the neighborhood with offsets [-8, 8]
    for size, mx, my, name, templ_map in candidates:
        templ_flat = [val for row in templ_map for val in row]

        for dx in range(-8, 9):
            for dy in range(-8, 9):
                x = w - mx - size + dx
                y = h - my - size + dy
                if x < 0 or y < 0 or x + size > w or y + size > h:
                    continue

                patch = [img_gray_pixels[x + c, y + r] / 255.0 for r in range(size) for c in range(size)]

                score = ncc(patch, templ_flat)
                if score > best_score:
                    best_score = score
                    best_alignment = {"size": size, "x": x, "y": y, "name": name, "template": templ_map, "score": score}

    if verbose:
        if best_alignment:
            logger.info(
                f"Auto-alignment best match: {best_alignment['name']} at "
                f"({best_alignment['x']}, {best_alignment['y']}) with score {best_alignment['score']:.4f}"
            )
        else:
            logger.info("No watermark match found during auto-alignment.")

    return best_alignment


class GeminiWatermarkRemover(BaseModule):
    """Module responsible for detecting and unblending Gemini watermarks."""

    def process(self, image: Any) -> Any:
        verbose = self.config.get("verbose", False)
        return self._remove_watermark(image, verbose=verbose)

    def _remove_watermark(self, image: Any, verbose: bool = False) -> Any:
        """
        Remove Gemini watermark from image using reverse alpha blending with auto-alignment.
        Args:
            image: PIL Image, file path, or bytes
            verbose: Print debug information
        Returns:
            PIL Image with watermark removed
        """
        if isinstance(image, (str, Path)):
            img = Image.open(image)
        elif isinstance(image, bytes):
            img = Image.open(BytesIO(image))
        elif isinstance(image, Image.Image):
            img = image
        else:
            raise ValueError(f"Unsupported image type: {type(image)}")

        # Ensure image is in RGB or RGBA mode
        has_alpha = "A" in img.getbands() or "transparency" in img.info
        img = img.convert("RGBA" if has_alpha else "RGB")

        # Run auto-alignment
        img_gray = img.convert("L")
        alignment = find_best_watermark_alignment(img_gray, verbose)

        if not alignment or alignment["score"] < 0.45:
            if verbose:
                logger.info("Watermark match confidence too low, returning image unchanged.")
            return img

        size = alignment["size"]
        x = alignment["x"]
        y = alignment["y"]
        alpha_map = alignment["template"]

        ALPHA_THRESHOLD = 0.002
        MAX_ALPHA = 0.99
        pixels = img.load()

        pixels_modified = 0

        for row in range(size):
            for col in range(size):
                alpha_val = alpha_map[row][col]
                u = abs(alpha_val)

                # Negative values indicate dark polarity (logo value = 0)
                logo_val = 0.0 if alpha_val < 0 else 255.0

                if u < ALPHA_THRESHOLD:
                    continue

                p = min(u, MAX_ALPHA)
                one_minus_p = 1.0 - p

                ix = x + col
                iy = y + row

                if 0 <= ix < img.width and 0 <= iy < img.height:
                    px = pixels[ix, iy]
                    r, g, b = px[0], px[1], px[2]
                    orig_r = max(0, min(255, round((r - p * logo_val) / one_minus_p)))
                    orig_g = max(0, min(255, round((g - p * logo_val) / one_minus_p)))
                    orig_b = max(0, min(255, round((b - p * logo_val) / one_minus_p)))

                    if has_alpha:
                        pixels[ix, iy] = (orig_r, orig_g, orig_b, px[3])
                    else:
                        pixels[ix, iy] = (orig_r, orig_g, orig_b)
                    pixels_modified += 1

        if verbose:
            logger.info(f"Watermark successfully removed. Pixels modified: {pixels_modified}")

        return img
