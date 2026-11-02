import logging
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from image_processor.modules.interfaces import BaseModule

_CASCADE_PATH = Path(__file__).parent / "models" / "haarcascade_frontalface_default.xml"
logger = logging.getLogger(__name__)


class FaceDetector(BaseModule):
    """Module responsible for detecting the bounds of the largest face."""

    def process(self, image: Any) -> dict[str, int] | None:
        # Convert PIL Image to grayscale NumPy array for OpenCV
        np_img = np.array(image.convert("L"))
        gray = cv2.equalizeHist(np_img)

        scale_factor = self.config.get("scale_factor", 1.1)
        min_neighbors = self.config.get("min_neighbors", 5)
        min_size = self.config.get("min_size", (30, 30))
        min_size = tuple(min_size) if isinstance(min_size, (list, tuple)) and len(min_size) == 2 else (30, 30)

        cascade = cv2.CascadeClassifier(str(_CASCADE_PATH))
        faces = cascade.detectMultiScale(
            gray,
            scaleFactor=scale_factor,
            minNeighbors=min_neighbors,
            minSize=min_size,
        )

        if len(faces) == 0:
            logger.warning("No face detected")
            return None

        # Return the largest face by area
        x, y, w, h = max(faces, key=lambda f: f[2] * f[3])
        # Convert numpy types to native Python ints
        return {
            "x": int(x),
            "y": int(y),
            "w": int(w),
            "h": int(h),
        }
