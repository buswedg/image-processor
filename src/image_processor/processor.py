import logging
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter, ImageOps, PngImagePlugin

from image_processor.models import GeometryConfig, OutputConfig, VariantConfig
from image_processor.modules.face_detector import FaceDetector
from image_processor.modules.gemini_watermark_remover import GeminiWatermarkRemover

PngImagePlugin.MAX_TEXT_CHUNK = 100 * 1024 * 1024
logger = logging.getLogger(__name__)


class ImageProcessor:
    """Resizes, crops, and optimizes images based on dynamic profiles."""

    def __init__(self, profiles: dict[str, Any]) -> None:
        self.profiles = profiles or {}

    def process_image(
        self,
        variant_name: str,
        source_path: str | Path,
        destination_dir: str | Path,
        target_name: str | None = None,
    ) -> str | None:
        """
        Process a single image against a profile variant.
        Args:
            variant_name: The variant key to apply from profiles.toml.
            source_path: Path to the source image file.
            destination_dir: Directory to save the processed image.
            target_name: Optional output filename stem without extension.
        Returns:
            The destination path, or None if the image was skipped.
        """
        src_p = Path(source_path)
        if not src_p.exists():
            logger.warning(f"Source file not found: {source_path}")
            return None

        profile: VariantConfig | None = self.profiles.get(variant_name)
        if not profile:
            logger.warning(f"Unknown variant '{variant_name}'. Skipping.")
            return None

        # Prevent dictionary mutation side-effects by shallow copying
        output_cfg: OutputConfig = profile.get("output", {}).copy()
        geometry_cfg: GeometryConfig = profile.get("geometry", {}).copy()
        color_cfg = profile.get("color", {}).copy()
        filters_cfg = profile.get("filters", {}).copy()
        metadata_cfg = profile.get("metadata", {}).copy()
        modules_cfg = profile.get("modules", {}).copy()

        fmt = (output_cfg.get("format") or "JPEG").upper()
        ext = ".png" if fmt == "PNG" else ".jpg"
        dest_name = target_name or src_p.stem
        naming = output_cfg.get("naming", "{name}")
        dest_name = naming.format(name=dest_name, profile=variant_name, width=0, ext=ext.replace(".", ""))
        destination_path = str(Path(destination_dir) / (dest_name + ext))

        try:
            img = Image.open(src_p).convert("RGBA")

            # --- Modules (run before geometry) ---
            if "gemini_watermark_remover" in modules_cfg:
                wm_params = (
                    modules_cfg["gemini_watermark_remover"]
                    if isinstance(modules_cfg["gemini_watermark_remover"], dict)
                    else {}
                )
                logger.info("Running watermark removal...")
                remover = GeminiWatermarkRemover(config=wm_params)
                img = remover.process(img)

            # --- Core Operations ---
            img = self._apply_geometry(img, geometry_cfg, modules_cfg)
            img = self._apply_color(img, color_cfg)
            img = self._apply_filters(img, filters_cfg)

            # --- Output & Metadata ---
            output_cfg.pop("naming", None)
            destination_path = self._save_image(img, destination_path, output_cfg, metadata_cfg)

        except Exception as e:
            logger.error(f"Failed to process '{source_path}': {e}", exc_info=True)
            return None

        return destination_path

    # ------------------------------------------------------------------ #
    #  Geometry                                                            #
    # ------------------------------------------------------------------ #

    def _apply_geometry(self, img: Any, cfg: dict[str, Any], modules: dict[str, Any] | None = None) -> Any:
        if not cfg:
            return img

        logger.info("Applying geometry operations...")

        # Rotate
        if cfg.get("rotate"):
            logger.info(f"  Rotating image by {-cfg['rotate']} degrees")
            img = img.rotate(-cfg["rotate"], expand=True, resample=Image.Resampling.BICUBIC)

        # Flip
        flip = cfg.get("flip")
        if flip:
            logger.info(f"  Flipping image: {flip}")
            if flip == "horizontal":
                img = img.transpose(Image.FLIP_LEFT_RIGHT)
            elif flip == "vertical":
                img = img.transpose(Image.FLIP_TOP_BOTTOM)
            elif flip == "both":
                img = img.transpose(Image.ROTATE_180)

        # Trim
        if cfg.get("trim"):
            logger.info("  Trimming blank boundaries")
            bbox = img.getbbox()
            if bbox:
                img = img.crop(bbox)

        # Size / Aspect / Crop
        size = cfg.get("size")
        aspect = cfg.get("aspect")
        crop_mode = cfg.get("crop_mode", "center")
        bg_color = cfg.get("bg_color", "transparent")
        if bg_color == "transparent":
            # Image.new needs a concrete color; transparent padding applies to alpha modes
            bg_color = (0, 0, 0, 0) if img.mode in ("RGBA", "LA") else (0, 0, 0)
        padding = cfg.get("padding", [0, 0, 0, 0])

        # Dynamic Resampling Filter Selection
        RESAMPLE_MAP = {
            "nearest": Image.Resampling.NEAREST,
            "box": Image.Resampling.BOX,
            "bilinear": Image.Resampling.BILINEAR,
            "hamming": Image.Resampling.HAMMING,
            "bicubic": Image.Resampling.BICUBIC,
            "lanczos": Image.Resampling.LANCZOS,
        }
        filter_name = cfg.get("resample", "lanczos").lower()
        resample_filter = RESAMPLE_MAP.get(filter_name, Image.Resampling.LANCZOS)

        face_cropped = False
        if modules and "face_detector" in modules and size:
            fc_params = modules["face_detector"] if isinstance(modules["face_detector"], dict) else {}

            # Pass nested 'detector' config if defined, else fallback to root config
            detector_config = fc_params.get("detector", fc_params)
            detector = FaceDetector(config=detector_config)
            face_res = detector.process(img)

            logger.info(f"Detected face box: {face_res}")
            if face_res:
                # Extract nested 'crop' config if defined, else fallback to root config
                crop_config = fc_params.get("crop", fc_params)
                vertical_bias = crop_config.get("vertical_bias", crop_config.get("center_bias", 0.85))
                horiz_bias = crop_config.get("horizontal_bias", 0.5)

                zoom = crop_config.get("zoom", 1.0)
                crop_scale = 2.0 / zoom

                fx, fy, fw, fh = face_res["x"], face_res["y"], face_res["w"], face_res["h"]
                cx = fx + int(fw * horiz_bias)
                cy = fy + int(fh * vertical_bias)

                target_w, target_h = size
                target_aspect = target_w / target_h

                crop_h = fh * crop_scale * 2.0
                crop_w = crop_h * target_aspect

                # Constrain crop region to image bounds
                if crop_w > img.width or crop_h > img.height:
                    scale = min(img.width / crop_w, img.height / crop_h)
                    crop_w *= scale
                    crop_h *= scale

                left = max(0, min(cx - crop_w // 2, img.width - crop_w))
                top = max(0, min(cy - crop_h // 2, img.height - crop_h))
                logger.info(f"Crop coordinates: cx={cx}, left={left}, crop_w={crop_w}, img.width={img.width}")

                img = img.crop((int(left), int(top), int(left + crop_w), int(top + crop_h)))
                img = img.resize((target_w, target_h), resample_filter)
                face_cropped = True

        if not face_cropped and size:
            target_w, target_h = size
            if crop_mode == "fill":
                img = ImageOps.fit(img, (target_w, target_h), method=resample_filter)
            elif crop_mode == "fit" or crop_mode == "contain":
                img = ImageOps.contain(img, (target_w, target_h), method=resample_filter)
                # Pad to exact size
                new_img = Image.new(img.mode, (target_w, target_h), bg_color)
                offset_x = (target_w - img.width) // 2
                offset_y = (target_h - img.height) // 2
                new_img.paste(img, (offset_x, offset_y))
                img = new_img
            else:
                # Default: center crop then resize
                if aspect:
                    if isinstance(aspect, str) and ":" in aspect:
                        w, h = map(float, aspect.split(":"))
                        aspect = w / h
                    img = self._enforce_aspect(img, aspect)
                img = img.resize((target_w, target_h), resample_filter)

        elif aspect:
            if isinstance(aspect, str) and ":" in aspect:
                w, h = map(float, aspect.split(":"))
                aspect = w / h
            img = self._enforce_aspect(img, aspect)

        max_dim = cfg.get("max_dim")
        if max_dim:
            max_w, max_h = max_dim
            if img.width > max_w or img.height > max_h:
                scale = min(max_w / img.width, max_h / img.height)
                new_w, new_h = int(img.width * scale), int(img.height * scale)
                logger.info(f"  Constraining image dimensions to max_dim: {max_dim} (resized to {new_w}x{new_h})")
                img = img.resize((new_w, new_h), resample_filter)

        # Padding
        if padding and any(p != 0 for p in padding):
            top, right, bottom, left = padding
            logger.info(f"  Applying padding: top={top}, right={right}, bottom={bottom}, left={left}")
            new_w = img.width + left + right
            new_h = img.height + top + bottom
            new_img = Image.new(img.mode, (new_w, new_h), bg_color)
            new_img.paste(img, (left, top))
            img = new_img

        return img

    def _enforce_aspect(self, img: Any, target_aspect: float) -> Any:
        img_aspect = img.width / img.height
        if abs(img_aspect - target_aspect) < 0.01:
            return img

        if img_aspect > target_aspect:
            target_height = img.height
            target_width = int(target_height * target_aspect)
        else:
            target_width = img.width
            target_height = int(target_width / target_aspect)

        left = (img.width - target_width) // 2
        top = (img.height - target_height) // 2
        return img.crop((left, top, left + target_width, top + target_height))

    # ------------------------------------------------------------------ #
    #  Color                                                               #
    # ------------------------------------------------------------------ #

    def _apply_color(self, img: Any, cfg: dict[str, Any]) -> Any:
        if not cfg:
            return img

        # Split alpha channel if exists to preserve transparency
        has_alpha = "A" in img.getbands()
        if has_alpha:
            r, g, b, a = img.split()
            rgb_img = Image.merge("RGB", (r, g, b))
        else:
            rgb_img = img

        logger.info("Applying color adjustments...")

        if cfg.get("auto_levels"):
            logger.info("  Applying auto levels histogram stretch")
            histogram = rgb_img.histogram()
            lst = [i for i, v in enumerate(histogram) if v > 0]
            if lst:
                minimum, maximum = lst[0], lst[-1]
                range_val = maximum - minimum
                if range_val > 0:
                    rgb_img = rgb_img.point(lambda p: (p - minimum) * 255 / range_val)

        if cfg.get("exposure"):
            logger.info(f"  Adjusting exposure: {cfg['exposure']} EV")
            factor = 2 ** cfg["exposure"]
            rgb_img = rgb_img.point(lambda p: min(255, p * factor))

        if cfg.get("brightness", 1.0) != 1.0:
            logger.info(f"  Adjusting brightness: {cfg['brightness']}")
            rgb_img = ImageEnhance.Brightness(rgb_img).enhance(cfg["brightness"])

        if cfg.get("contrast", 1.0) != 1.0:
            logger.info(f"  Adjusting contrast: {cfg['contrast']}")
            rgb_img = ImageEnhance.Contrast(rgb_img).enhance(cfg["contrast"])

        if cfg.get("saturation", 1.0) != 1.0:
            logger.info(f"  Adjusting saturation: {cfg['saturation']}")
            rgb_img = ImageEnhance.Color(rgb_img).enhance(cfg["saturation"])

        if cfg.get("gamma", 1.0) != 1.0:
            logger.info(f"  Adjusting gamma: {cfg['gamma']}")
            rgb_img = rgb_img.point(lambda p: 255 * (p / 255) ** (1.0 / cfg["gamma"]))

        tone = cfg.get("color_tone")
        if tone:
            logger.info(f"  Applying color tone preset: {tone}")
            if tone == "sepia":
                # Sepia tone implementation
                gray = rgb_img.convert("L")
                r_band, g_band, b_band = gray.split()
                r_band = r_band.point(lambda p: min(255, int(p * 1.2)))
                g_band = g_band.point(lambda p: min(255, int(p * 0.9)))
                b_band = b_band.point(lambda p: min(255, int(p * 0.8)))
                rgb_img = Image.merge("RGB", (r_band, g_band, b_band))
            elif tone == "grayscale":
                rgb_img = rgb_img.convert("L")
            elif tone == "invert":
                rgb_img = ImageOps.invert(rgb_img.convert("RGB"))

        # Merge back alpha channel if we split it
        if has_alpha:
            if rgb_img.mode != "RGB":
                rgb_img = rgb_img.convert("RGB")
            r, g, b = rgb_img.split()
            return Image.merge("RGBA", (r, g, b, a))
        return rgb_img

    # ------------------------------------------------------------------ #
    #  Filters                                                             #
    # ------------------------------------------------------------------ #

    def _apply_filters(self, img: Any, cfg: dict[str, Any]) -> Any:
        if not cfg:
            return img

        # Dynamic Resampling Filter Selection (also used for pixelate)
        RESAMPLE_MAP = {
            "nearest": Image.Resampling.NEAREST,
            "box": Image.Resampling.BOX,
            "bilinear": Image.Resampling.BILINEAR,
            "hamming": Image.Resampling.HAMMING,
            "bicubic": Image.Resampling.BICUBIC,
            "lanczos": Image.Resampling.LANCZOS,
        }
        resample_filter = RESAMPLE_MAP.get(cfg.get("resample", "nearest").lower(), Image.Resampling.NEAREST)

        logger.info("Applying filter adjustments...")

        if cfg.get("sharpen"):
            logger.info(f"  Applying unsharp mask sharpening: {cfg['sharpen']}")
            img = img.filter(ImageFilter.UnsharpMask(radius=2, percent=cfg["sharpen"] * 100, threshold=3))

        if cfg.get("blur_gaussian"):
            logger.info(f"  Applying Gaussian blur: radius={cfg['blur_gaussian']}px")
            img = img.filter(ImageFilter.GaussianBlur(radius=cfg["blur_gaussian"]))

        if cfg.get("pixelate"):
            size = cfg["pixelate"]
            logger.info(f"  Pixelating: block_size={size}px")
            img = img.resize((img.width // size, img.height // size), resample_filter)
            img = img.resize((img.width * size, img.height * size), resample_filter)

        if cfg.get("vignette"):
            logger.info(f"  Applying vignette: intensity={cfg['vignette']}")
            img = self._apply_vignette(img, cfg["vignette"])

        return img

    def _apply_vignette(self, img: Any, intensity: float) -> Any:
        has_alpha = "A" in img.getbands()
        if has_alpha:
            r, g, b, a = img.split()
            rgb_img = Image.merge("RGB", (r, g, b))
        else:
            rgb_img = img

        img_np = np.array(rgb_img)
        h, w = img_np.shape[:2]
        channels = img_np.shape[2] if len(img_np.shape) > 2 else 1

        y, x = np.ogrid[:h, :w]
        center_y, center_x = h / 2, w / 2
        max_dist = np.sqrt(center_x**2 + center_y**2)
        mask = np.sqrt((x - center_x) ** 2 + (y - center_y) ** 2) / max_dist
        mask = 1 - np.clip(mask * intensity, 0, 1)

        # Handle channels dynamically for grayscale vs RGB vignette
        if channels == 3:
            mask = np.stack([mask] * 3, axis=-1)
        elif channels == 4:
            mask = np.stack([mask] * 3 + [np.ones_like(mask)], axis=-1)

        img_np = np.clip(img_np * mask, 0, 255).astype(np.uint8)

        rgb_vignette = Image.fromarray(img_np)
        if has_alpha:
            r_v, g_v, b_v = rgb_vignette.split()
            return Image.merge("RGBA", (r_v, g_v, b_v, a))
        return rgb_vignette

    # ------------------------------------------------------------------ #
    #  Output & Metadata                                                   #
    # ------------------------------------------------------------------ #

    def _save_image(
        self,
        img: Any,
        destination_path: str | Path,
        output_cfg: dict[str, Any],
        metadata_cfg: dict[str, Any],
    ) -> str:
        p_out = Path(destination_path)
        p_out.parent.mkdir(parents=True, exist_ok=True)

        fmt = (output_cfg.get("format") or "JPEG").upper()
        if fmt in ("JPEG",) and img.mode in ("RGBA", "LA", "P"):
            bg = Image.new("RGB", img.size, (255, 255, 255))
            bg.paste(img, mask=img.split()[-1])
            img = bg

        quality = output_cfg.get("quality", 85)
        size_mb = output_cfg.get("size_mb")
        optimize = output_cfg.get("optimize", True)

        strip_exif = metadata_cfg.get("strip_exif", True)
        dpi = metadata_cfg.get("dpi")

        info = {}
        if dpi:
            info["dpi"] = (dpi, dpi)
        if not strip_exif:
            info["exif"] = img.info.get("exif")

        if size_mb:
            temp_path = str(p_out) + ".temp"
            p_temp = Path(temp_path)
            q = quality
            try:
                while q >= 10:
                    try:
                        img.save(p_temp, format=fmt, quality=q, optimize=optimize, **info)
                        if p_temp.stat().st_size / (1024 * 1024) <= size_mb:
                            break
                    except Exception as e:
                        logger.error(f"Error saving temp quality {q}: {e}")
                        break
                    q -= 5
                if p_temp.exists():
                    p_temp.replace(p_out)
            finally:
                if p_temp.exists():
                    p_temp.unlink()
            return str(p_out)

        img.save(p_out, format=fmt, quality=quality, optimize=optimize, **info)
        return str(p_out)
