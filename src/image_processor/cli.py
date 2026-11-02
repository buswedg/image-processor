import argparse
import sys

from image_processor.core import config
from image_processor.core.logger import setup_logger
from image_processor.core.utils import enable_ansi_utf8
from image_processor.processor import ImageProcessor

enable_ansi_utf8()


def main() -> None:
    """Parse CLI arguments and dispatch to the requested command."""
    parser = argparse.ArgumentParser(
        description="image-processor - Resize, crop, and optimize images based on configurable profiles"
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="Enable verbose (DEBUG) logging")

    subparsers = parser.add_subparsers(dest="command", required=True, help="Execution mode")

    p_parser = subparsers.add_parser("profile", help="Process image using a variant from profiles.toml")
    p_parser.add_argument("source", help="Path to the source image file")
    p_parser.add_argument(
        "-p",
        "--profile",
        required=True,
        help="Variant key to apply (e.g. portrait-full, icon, logo)",
    )
    p_parser.add_argument(
        "-d",
        "--dest",
        default=".",
        help="Destination directory to save the processed image (default: current directory)",
    )
    p_parser.add_argument(
        "-n",
        "--name",
        help="Optional custom output filename stem (without extension)",
    )

    args = parser.parse_args()

    logger = setup_logger(verbose=args.verbose)

    variants = config.settings.profiles
    if not variants:
        logger.error(f"No variants found in {config.PROFILES_PATH}. Please run setup.bat.")
        sys.exit(1)

    profile_name = args.profile
    if profile_name not in variants:
        logger.error(f"Variant '{profile_name}' not found in profiles.toml.")
        sys.exit(1)

    processor = ImageProcessor(variants)
    output_path = processor.process_image(
        variant_name=profile_name,
        source_path=args.source,
        destination_dir=args.dest,
        target_name=args.name,
    )

    if output_path:
        logger.info(f"Image successfully processed and saved to: {output_path}")
        sys.exit(0)
    else:
        logger.error("Image processing failed.")
        sys.exit(1)


if __name__ == "__main__":
    main()
