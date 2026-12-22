import re
from typing import Any, Dict, List, Optional, Tuple
from PIL import Image
from pydantic import BaseModel, Field
from app.logging.logger import logger
from app.perception.ocr import OCRResult


class TextFormatInfo(BaseModel):
    font_size_estimate: int
    size_tier: str  # "heading" | "body" | "caption"
    text_case: str  # "ALL_CAPS" | "Title Case" | "lowercase" | "mixed" | "numeric"
    tone: str  # "action_button" | "column_header" | "form_label" | "data_value" | "status_badge" | "general_text"
    is_clickable_button_style: bool = False
    background_type: str = "normal"  # "colored_button" | "dark" | "light"


class TableColumn(BaseModel):
    name: str
    header_bbox: Tuple[int, int, int, int]
    x_range: Tuple[int, int]
    cells: List[Dict[str, Any]] = Field(default_factory=list)


class LayoutStructure(BaseModel):
    columns: List[TableColumn] = Field(default_factory=list)
    form_fields: Dict[str, Tuple[int, int]] = Field(default_factory=dict)  # label -> input click point
    buttons: List[Dict[str, Any]] = Field(default_factory=list)


class LayoutAnalyzer:
    """
    Intelligent Layout, Typography & Visual Structure Analyzer.
    Identifies text tone, formatting, column alignments, tabular structures,
    and accurately distinguishes Buttons, Column Headers, Form Labels, and Input Fields.
    """

    BUTTON_ACTION_WORDS = {
        "login", "sign in", "signin", "submit", "save", "add", "buy", "sell",
        "download", "export", "search", "open", "delete", "ok", "cancel",
        "clear", "close", "confirm", "update", "proceed", "edit", "view",
        "print", "upload", "filter", "apply", "refresh", "back", "next",
        "preview", "reset", "logout", "purchase"
    }

    COLUMN_HEADER_WORDS = {
        "date", "particulars", "debit", "credit", "balance", "currency",
        "amount", "rate", "action", "status", "id", "name", "type",
        "total", "description", "time", "voucher", "ledger", "account",
        "s.no", "sr no", "sl no", "remarks", "category", "inr"
    }

    FORM_LABEL_WORDS = {
        "user id", "username", "password", "currency amount", "rate (inr)",
        "rate", "account", "from", "to", "date", "amount", "notes",
        "select account", "enter username", "enter password", "type currency"
    }

    def analyze_typography(
        self,
        text: str,
        bbox: Tuple[int, int, int, int],
        image: Optional[Image.Image] = None,
    ) -> TextFormatInfo:
        """Analyze font size, text casing, tone, and visual button characteristics."""
        clean_text = text.strip()
        h = max(1, bbox[3] - bbox[1])
        w = max(1, bbox[2] - bbox[0])

        # 1. Font Size Tier
        if h >= 22:
            size_tier = "heading"
        elif h >= 13:
            size_tier = "body"
        else:
            size_tier = "caption"

        # 2. Text Casing
        if clean_text.isupper() and len(clean_text) > 1:
            text_case = "ALL_CAPS"
        elif clean_text.istitle():
            text_case = "Title Case"
        elif clean_text.islower():
            text_case = "lowercase"
        elif re.match(r'^[\d\s.,₹$€£¥+-]+$', clean_text):
            text_case = "numeric"
        else:
            text_case = "mixed"

        # 3. Tone & Semantic Element Classification
        clean_lower = clean_text.lower().rstrip(":")
        has_digits = any(c.isdigit() for c in clean_text)
        has_currency = bool(re.search(r'\b(aed|usd|inr|eur|gbp|rs)\b', clean_lower)) or any(sym in clean_text for sym in ["$", "€", "₹", "£"])
        tone = "general_text"

        if clean_text.endswith(":") or clean_lower in self.FORM_LABEL_WORDS:
            tone = "form_label"
        elif has_currency or text_case == "numeric" or (has_digits and not any(bw in clean_lower for bw in self.BUTTON_ACTION_WORDS)):
            tone = "data_value"
        elif any(bw in clean_lower for bw in self.BUTTON_ACTION_WORDS) and len(clean_lower.split()) <= 4:
            tone = "action_button"
        elif clean_lower in self.COLUMN_HEADER_WORDS or (text_case == "ALL_CAPS" and not has_digits and len(clean_lower.split()) <= 3):
            tone = "column_header"

        # 4. Button Visual Features (Contrast & Border check)
        is_button_style = False
        bg_type = "normal"

        if image and 0 <= bbox[0] < image.width and 0 <= bbox[1] < image.height:
            try:
                # Sample center pixel color and surrounding pixel color
                cx = (bbox[0] + bbox[2]) // 2
                cy = (bbox[1] + bbox[3]) // 2
                center_rgb = image.getpixel((min(image.width - 1, cx), min(image.height - 1, cy)))
                if isinstance(center_rgb, tuple) and len(center_rgb) >= 3:
                    r, g, b = center_rgb[:3]
                    luminance = 0.299 * r + 0.587 * g + 0.114 * b
                    # If button has a distinctive colored or dark background
                    if luminance < 140 or (abs(r - g) > 25 or abs(g - b) > 25):
                        bg_type = "colored_button"
                        is_button_style = True
            except Exception:
                pass

        if tone == "action_button" and (w / h <= 8.0):
            is_button_style = True

        return TextFormatInfo(
            font_size_estimate=h,
            size_tier=size_tier,
            text_case=text_case,
            tone=tone,
            is_clickable_button_style=is_button_style,
            background_type=bg_type,
        )

    def detect_columns_and_tables(self, boxes: List[OCRResult]) -> List[TableColumn]:
        """
        Group OCR boxes into vertical table columns by matching X-coordinate ranges.
        Identifies column headers and column data cells.
        """
        if not boxes:
            return []

        # Find candidate column headers: items with column header tone or in upper section
        header_candidates: List[OCRResult] = []
        for b in boxes:
            b_lower = b.text.lower().strip()
            if b_lower in self.COLUMN_HEADER_WORDS or (b.text.isupper() and len(b.text) > 2 and len(b.text.split()) <= 2):
                header_candidates.append(b)

        columns: List[TableColumn] = []

        for h_box in header_candidates:
            hx1, hy1, hx2, hy2 = h_box.bbox
            col_x1 = max(0, hx1 - 15)
            col_x2 = hx2 + 25

            # Find all cells beneath this header within the same column width
            cells: List[Dict[str, Any]] = []
            for b in boxes:
                if b == h_box:
                    continue
                bx1, by1, bx2, by2 = b.bbox
                # Below the header and aligned within column X range
                if by1 > hy1 and (col_x1 <= (bx1 + bx2) // 2 <= col_x2):
                    cells.append({
                        "text": b.text,
                        "bbox": b.bbox,
                        "center": b.center,
                        "y_distance": by1 - hy2,
                    })

            # Sort cells vertically from top to bottom
            cells.sort(key=lambda c: c["bbox"][1])

            columns.append(TableColumn(
                name=h_box.text.strip(),
                header_bbox=h_box.bbox,
                x_range=(col_x1, col_x2),
                cells=cells,
            ))

        logger.info(f"LayoutAnalyzer: Detected {len(columns)} table/grid columns ({[c.name for c in columns]})")
        return columns

    def find_form_input_point(
        self,
        label_box: OCRResult,
        all_boxes: List[OCRResult],
        screen_img: Image.Image,
    ) -> Tuple[int, int]:
        """
        Given a form label (e.g. 'User ID' or 'Rate (INR)'),
        calculate the exact click coordinate for its associated input field.
        """
        lx1, ly1, lx2, ly2 = label_box.bbox
        label_h = ly2 - ly1

        # Check 1: Input field directly below the label (common in web forms)
        # Typically 25-45 pixels below the label center
        below_y = ly2 + int(label_h * 1.2)
        below_x = lx1 + 50

        # Check 2: Input field directly to the right of the label (horizontal layout)
        right_x = lx2 + 60
        right_y = (ly1 + ly2) // 2

        # In ERPs (like accounts login or currency form), fields are predominantly stacked vertically
        # Ensure coordinates are within screen dimensions
        safe_x = min(screen_img.width - 20, max(20, below_x))
        safe_y = min(screen_img.height - 20, max(20, below_y))

        return safe_x, safe_y


# Global singleton
layout_analyzer = LayoutAnalyzer()
