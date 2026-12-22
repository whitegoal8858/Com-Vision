import base64
import io
from typing import Optional, Tuple
from PIL import Image
from config.settings import settings
from app.logging.logger import logger


class VisionProcessor:
    """Handles image optimization, downscaling, high-res crops, and base64 serialization."""

    def __init__(self):
        self.config = settings.screen

    @staticmethod
    def to_base64_jpeg(image: Image.Image, quality: int = 80) -> str:
        """Convert PIL Image to base64 JPEG string."""
        if image.mode in ("RGBA", "P"):
            image = image.convert("RGB")
        buffered = io.BytesIO()
        image.save(buffered, format="JPEG", quality=quality, optimize=True)
        return base64.b64encode(buffered.getvalue()).decode("utf-8")

    def prepare_observation_image(
        self,
        full_image: Image.Image,
        downscale: Optional[float] = None,
        max_dimension: int = 1280,
    ) -> Tuple[Image.Image, float]:
        """
        Resize image to reduce tokens and latency while preserving aspect ratio.
        Returns: (processed_image, scale_factor_applied)
        """
        w, h = full_image.size
        scale = downscale if downscale is not None else self.config.downscale_factor

        # If image is larger than max_dimension, downscale further
        max_curr = max(w, h)
        if max_curr > max_dimension:
            scale = min(scale, max_dimension / max_curr)

        if scale >= 0.99:
            return full_image.copy(), 1.0

        new_w = max(1, int(w * scale))
        new_h = max(1, int(h * scale))
        resized = full_image.resize((new_w, new_h), Image.Resampling.LANCZOS)
        return resized, scale

    @staticmethod
    def scale_coordinates_to_screen(
        x: float,
        y: float,
        scale_factor: float,
        crop_offset: Tuple[int, int] = (0, 0),
    ) -> Tuple[int, int]:
        """
        Map model coordinates (from downscaled or cropped image) back to real screen coordinates.
        """
        real_x = int(round(x / scale_factor)) + crop_offset[0]
        real_y = int(round(y / scale_factor)) + crop_offset[1]
        return real_x, real_y

    @staticmethod
    def crop_region_around_point(
        image: Image.Image,
        center_x: int,
        center_y: int,
        crop_w: int = 400,
        crop_h: int = 400,
    ) -> Tuple[Image.Image, Tuple[int, int]]:
        """
        Crop high-resolution box around a candidate point for detailed OCR / verification.
        Returns: (cropped_image, (offset_x, offset_y))
        """
        img_w, img_h = image.size
        x1 = max(0, center_x - crop_w // 2)
        y1 = max(0, center_y - crop_h // 2)
        x2 = min(img_w, x1 + crop_w)
        y2 = min(img_h, y1 + crop_h)

        cropped = image.crop((x1, y1, x2, y2))
        return cropped, (x1, y1)


# Global vision processor instance
vision = VisionProcessor()
