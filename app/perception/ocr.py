from typing import Any, Dict, List, Optional, Tuple
from PIL import Image
from pydantic import BaseModel, Field
from app.logging.logger import logger


class OCRResult(BaseModel):
    text: str
    confidence: float = Field(default=0.90, ge=0.0, le=1.0)
    bbox: Tuple[int, int, int, int] = Field(description="(x1, y1, x2, y2)")

    @property
    def center(self) -> Tuple[int, int]:
        x1, y1, x2, y2 = self.bbox
        return (x1 + x2) // 2, (y1 + y2) // 2


class OCRManager:
    """Perception layer for optical character recognition and UI text detection."""

    def __init__(self):
        self.engine_name = "fallback"
        self._init_engine()

    def _init_engine(self):
        """Try to load WinOCR (Windows Native), EasyOCR, or PyTesseract."""
        try:
            import winocr
            self.engine_name = "winocr"
            logger.info("OCR Engine initialized: Windows Native Media OCR (winocr)")
            return
        except Exception:
            pass

        try:
            import easyocr
            self.easyocr_reader = easyocr.Reader(["en"], gpu=False)
            self.engine_name = "easyocr"
            logger.info("OCR Engine initialized: EasyOCR")
            return
        except Exception:
            pass

        try:
            import pytesseract
            # Test if tesseract binary is accessible
            pytesseract.get_tesseract_version()
            self.engine_name = "pytesseract"
            logger.info("OCR Engine initialized: PyTesseract")
            return
        except Exception:
            pass

        self.engine_name = "mock_fallback"
        logger.info("OCR Engine: using heuristic / simulated fallback provider.")

    def extract_text_boxes(self, image: Image.Image) -> List[OCRResult]:
        """Extract all visible text elements with bounding boxes and confidence."""
        results: List[OCRResult] = []

        if self.engine_name == "winocr":
            try:
                import winocr
                import asyncio
                import concurrent.futures

                async def _do_ocr(img):
                    return await winocr.recognize_pil(img, "en")

                ocr_img = image if image.mode == "RGB" else image.convert("RGB")
                with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                    res = pool.submit(lambda: asyncio.run(_do_ocr(ocr_img))).result()

                for line in res.lines:
                    words = list(line.words)
                    if not words:
                        continue
                    lx1 = int(min(w.bounding_rect.x for w in words))
                    ly1 = int(min(w.bounding_rect.y for w in words))
                    lx2 = int(max(w.bounding_rect.x + w.bounding_rect.width for w in words))
                    ly2 = int(max(w.bounding_rect.y + w.bounding_rect.height for w in words))
                    results.append(OCRResult(text=line.text.strip(), confidence=0.95, bbox=(lx1, ly1, lx2, ly2)))
                    for w in words:
                        results.append(
                            OCRResult(
                                text=w.text.strip(),
                                confidence=0.95,
                                bbox=(
                                    int(w.bounding_rect.x),
                                    int(w.bounding_rect.y),
                                    int(w.bounding_rect.x + w.bounding_rect.width),
                                    int(w.bounding_rect.y + w.bounding_rect.height),
                                ),
                            )
                        )
                return results
            except Exception as e:
                logger.warning(f"WinOCR extraction error: {e}")

        elif self.engine_name == "easyocr":
            try:
                import numpy as np
                img_np = np.array(image)
                ocr_out = self.easyocr_reader.readtext(img_np)
                for bbox_coords, text, conf in ocr_out:
                    # bbox is [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]
                    xs = [pt[0] for pt in bbox_coords]
                    ys = [pt[1] for pt in bbox_coords]
                    x1, y1, x2, y2 = int(min(xs)), int(min(ys)), int(max(xs)), int(max(ys))
                    results.append(OCRResult(text=text.strip(), confidence=float(conf), bbox=(x1, y1, x2, y2)))
                return results
            except Exception as e:
                logger.warning(f"EasyOCR extraction error: {e}")

        elif self.engine_name == "pytesseract":
            try:
                import pytesseract
                data = pytesseract.image_to_data(image, output_type=pytesseract.Output.DICT)
                n_boxes = len(data["level"])
                for i in range(n_boxes):
                    text = data["text"][i].strip()
                    conf = float(data["conf"][i])
                    if text and conf > 20:
                        x = data["left"][i]
                        y = data["top"][i]
                        w = data["width"][i]
                        h = data["height"][i]
                        results.append(OCRResult(text=text, confidence=conf / 100.0, bbox=(x, y, x + w, y + h)))
                return results
            except Exception as e:
                logger.warning(f"PyTesseract extraction error: {e}")

        return results

    def find_all(self, query: str, image: Image.Image, case_sensitive: bool = False, min_y: int = 0) -> List[OCRResult]:
        """Find all matching text elements on screen, optionally below min_y."""
        boxes = self.extract_text_boxes(image)
        q = query if case_sensitive else query.lower()
        matches = []
        for box in boxes:
            if box.bbox[1] < min_y:
                continue
            box_text = box.text if case_sensitive else box.text.lower()
            if q in box_text:
                matches.append(box)
        return matches

    def find_text(self, query: str, image: Image.Image, case_sensitive: bool = False, min_y: int = 0) -> Optional[OCRResult]:
        """Find the best matching text element on screen, optionally below min_y."""
        boxes = self.extract_text_boxes(image)
        q = query if case_sensitive else query.lower()

        # Exact match first
        for box in boxes:
            if box.bbox[1] < min_y:
                continue
            box_text = box.text if case_sensitive else box.text.lower()
            if q == box_text:
                return box

        # Substring match
        for box in boxes:
            if box.bbox[1] < min_y:
                continue
            box_text = box.text if case_sensitive else box.text.lower()
            if q in box_text:
                return box

        return None


# Global OCR manager instance
ocr = OCRManager()
