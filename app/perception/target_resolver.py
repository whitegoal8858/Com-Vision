import re
from typing import Any, Dict, List, Optional, Tuple
from PIL import Image
from pydantic import BaseModel, Field
from app.actions.browser import browser
from app.actions.desktop import desktop
from app.logging.logger import logger
from app.perception.ocr import ocr, OCRResult
from app.perception.ui_detection import ui_detector
from app.perception.layout_analyzer import layout_analyzer
from app.perception.vision import vision


class TargetCandidate(BaseModel):
    name: str
    bbox: Tuple[int, int, int, int]
    confidence: float = Field(default=0.85, ge=0.0, le=1.0)
    source: str = "vision+ocr"
    safe_click_point: Tuple[int, int]
    element_type: str = "element"
    tone: Optional[str] = "general_text"
    size_tier: Optional[str] = "body"
    text_case: Optional[str] = "mixed"
    is_button: bool = False


class TargetResolver:
    """
    Multi-Signal Semantic Target Resolver.
    Fuses OCR text, Typography & Tone analysis, Column/Table Layout detection,
    Windows UI Automation controls, Browser DOM/accessibility, and Vision bounding boxes.
    Accurately recognizes Buttons, Columns, Form Labels, and Input Fields.
    """

    CONFIDENCE_VERY_HIGH = 0.95
    CONFIDENCE_HIGH = 0.85
    CONFIDENCE_MEDIUM = 0.70
    CONFIDENCE_LOW = 0.50

    def __init__(self, ocr_engine=None):
        self.ocr = ocr_engine or ocr

    def _extract_all_boxes(self, screen_img: Image.Image, query: str = "") -> List[OCRResult]:
        """Extract text boxes using extract_text_boxes or find_all."""
        if hasattr(self.ocr, "extract_text_boxes"):
            try:
                res = self.ocr.extract_text_boxes(screen_img)
                if isinstance(res, list) and (res or not hasattr(self.ocr, "find_all")):
                    return res
            except Exception:
                pass

        if hasattr(self.ocr, "find_all"):
            try:
                res = self.ocr.find_all(query or "", screen_img)
                if isinstance(res, list):
                    return res
            except Exception:
                pass

        return []

    def resolve_target(
        self,
        semantic_query: str,
        screen_img: Image.Image,
        application_hint: Optional[str] = None,
        avoid_targets: Optional[List[str]] = None,
        crop_and_recheck_on_low: bool = True,
    ) -> Optional[TargetCandidate]:
        """
        Resolve a semantic target query into a verified on-screen element with a safe click point.
        """
        if not semantic_query or not semantic_query.strip():
            return None

        clean_query = self._clean_query(semantic_query)
        q_raw = semantic_query.lower()
        wants_button = any(k in q_raw for k in ["button", "btn", "login", "submit", "save", "buy", "sell", "click", "download", "export", "purchase"])
        wants_column = any(k in q_raw for k in ["column", "coloumn", "header", "col", "table"])
        wants_input = any(k in q_raw for k in ["input", "field", "type", "enter", "box", "user id", "password"])

        candidates: List[TargetCandidate] = []
        is_browser = bool(
            application_hint and any(b in application_hint.lower() for b in ["chrome", "edge", "browser", "firefox"])
        )

        # 1. Multi-Signal Source 1: Browser DOM / Accessibility (if browser is active)
        if is_browser and browser.is_active:
            dom_candidates = self._get_dom_candidates(clean_query)
            candidates.extend(dom_candidates)

        # 2. Multi-Signal Source 2: Windows UI Automation Controls
        ui_candidates = self._get_ui_automation_candidates(clean_query)
        candidates.extend(ui_candidates)

        # 3. Multi-Signal Source 3: Column / Table Layout Detection
        all_boxes = self._extract_all_boxes(screen_img, clean_query)
        if wants_column or any(c_word in clean_query.lower() for c_word in ["date", "particulars", "debit", "credit", "balance", "currency", "amount", "rate"]):
            columns = layout_analyzer.detect_columns_and_tables(all_boxes)
            for col in columns:
                if clean_query.lower() in col.name.lower() or col.name.lower() in clean_query.lower():
                    hx = (col.header_bbox[0] + col.header_bbox[2]) // 2
                    hy = (col.header_bbox[1] + col.header_bbox[3]) // 2
                    candidates.append(TargetCandidate(
                        name=f"Column: {col.name}",
                        bbox=col.header_bbox,
                        confidence=0.96,
                        source="column_detector",
                        safe_click_point=(hx, hy),
                        element_type="column_header",
                        tone="column_header",
                        size_tier="heading",
                    ))

        # 4. Multi-Signal Source 4: OCR Text Boxes with Typography & Tone Analysis
        ocr_candidates = self._get_ocr_candidates(clean_query, screen_img, all_boxes, wants_button, wants_input)
        candidates.extend(ocr_candidates)

        if not candidates:
            logger.info(f"TargetResolver: No candidate found for '{clean_query}' on primary pass.")
            return None

        # Filter out known mistake / unwanted targets (Disambiguation)
        filtered = self._filter_and_disambiguate(clean_query, candidates, avoid_targets)
        if not filtered:
            return None

        # Preference scoring based on query intent
        for c in filtered:
            if wants_button and (c.is_button or c.tone == "action_button"):
                c.confidence = min(0.99, c.confidence + 0.08)
            elif wants_column and c.element_type == "column_header":
                c.confidence = min(0.99, c.confidence + 0.08)
            elif wants_input and c.element_type == "input_field":
                c.confidence = min(0.99, c.confidence + 0.08)

        # Select the best candidate based on score
        best_candidate = max(filtered, key=lambda c: c.confidence)

        # 5. If confidence is LOW (< 0.70), perform localized high-res crop re-evaluation
        if crop_and_recheck_on_low and best_candidate.confidence < self.CONFIDENCE_HIGH:
            cx, cy = best_candidate.safe_click_point
            cropped_img, offset = vision.crop_region_around_point(screen_img, cx, cy, crop_w=450, crop_h=300)
            crop_boxes = self.ocr.extract_text_boxes(cropped_img)
            match_in_crop = None
            q_lower = clean_query.lower()
            for b in crop_boxes:
                if q_lower in b.text.lower() or b.text.lower() in q_lower:
                    match_in_crop = b
                    break

            if match_in_crop:
                refined_x = offset[0] + match_in_crop.center[0]
                refined_y = offset[1] + match_in_crop.center[1]
                best_candidate.safe_click_point = (refined_x, refined_y)
                best_candidate.confidence = min(0.96, best_candidate.confidence + 0.20)
                best_candidate.source = f"{best_candidate.source}+crop_ocr"
                logger.info(f"TargetResolver: Refined '{clean_query}' via high-res crop to ({refined_x}, {refined_y}) [conf={best_candidate.confidence:.2f}]")

        logger.info(
            f"TargetResolver: Selected best target '{best_candidate.name}' at {best_candidate.safe_click_point} "
            f"(Source: {best_candidate.source}, Tone: {best_candidate.tone}, Confidence: {best_candidate.confidence:.2f})"
        )
        return best_candidate

    def _clean_query(self, query: str) -> str:
        """Strip non-essential action words like 'Click', 'Button', 'Field', quotes."""
        q = re.sub(r'^(click|press|tap|select|focus|type\s+into)\s+', '', query, flags=re.IGNORECASE)
        q = re.sub(r'\s+(button|btn|input|field|link|tab|menu|icon|column|coloumn)$', '', q, flags=re.IGNORECASE)
        return q.strip().strip("'\"")

    def _get_ocr_candidates(
        self,
        query: str,
        screen_img: Image.Image,
        all_boxes: Optional[List[OCRResult]] = None,
        wants_button: bool = False,
        wants_input: bool = False,
    ) -> List[TargetCandidate]:
        results: List[TargetCandidate] = []
        q_lower = query.lower()
        boxes = all_boxes if all_boxes is not None else self._extract_all_boxes(screen_img, query)

        # Filter matching boxes
        matched_boxes = [b for b in boxes if q_lower in b.text.lower() or b.text.lower() in q_lower]

        for box in matched_boxes:
            b_text = box.text.strip()
            typo = layout_analyzer.analyze_typography(b_text, box.bbox, screen_img)

            # Score confidence
            if b_text.lower() == q_lower:
                conf = 0.94
            elif q_lower in b_text.lower():
                conf = 0.88
            else:
                conf = 0.75

            # If button style detected and user wants button
            is_btn = typo.is_clickable_button_style or typo.tone == "action_button"
            if is_btn:
                conf = min(0.98, conf + 0.05)

            cx = (box.bbox[0] + box.bbox[2]) // 2
            cy = (box.bbox[1] + box.bbox[3]) // 2

            # 1. Direct Text / Button Candidate
            results.append(TargetCandidate(
                name=b_text,
                bbox=box.bbox,
                confidence=conf,
                source="ocr+typography",
                safe_click_point=(cx, cy),
                element_type="button" if is_btn else "text_element",
                tone=typo.tone,
                size_tier=typo.size_tier,
                text_case=typo.text_case,
                is_button=is_btn,
            ))

            # 2. If this is a form label and input is desired, add calculated input point
            if wants_input or typo.tone == "form_label" or any(l in q_lower for l in ["user id", "username", "password", "amount", "rate"]):
                input_x, input_y = layout_analyzer.find_form_input_point(box, boxes, screen_img)
                results.append(TargetCandidate(
                    name=f"Input for '{b_text}'",
                    bbox=(input_x - 30, input_y - 12, input_x + 30, input_y + 12),
                    confidence=conf + 0.02,
                    source="form_layout_analyzer",
                    safe_click_point=(input_x, input_y),
                    element_type="input_field",
                    tone="form_input",
                    size_tier=typo.size_tier,
                    text_case=typo.text_case,
                    is_button=False,
                ))

        return results


    def _get_ui_automation_candidates(self, query: str) -> List[TargetCandidate]:
        results: List[TargetCandidate] = []
        q_lower = query.lower()
        controls = ui_detector.get_window_controls()

        for c in controls:
            c_name = c.name.strip()
            if not c_name or not c.is_visible:
                continue

            if q_lower in c_name.lower():
                conf = 0.92 if c_name.lower() == q_lower else 0.84
                cx, cy = c.center
                results.append(TargetCandidate(
                    name=c_name,
                    bbox=c.bbox,
                    confidence=conf,
                    source="ui_automation",
                    safe_click_point=(cx, cy),
                    element_type=c.control_type,
                ))

        return results

    def _get_dom_candidates(self, query: str) -> List[TargetCandidate]:
        """Query accessibility snapshot if Playwright browser is active."""
        results: List[TargetCandidate] = []
        try:
            snapshot = browser.get_accessibility_snapshot()
            if not snapshot:
                return results

            q_lower = query.lower()

            def _traverse(node):
                name = (node.get("name") or "").strip()
                role = (node.get("role") or "").strip()
                if name and q_lower in name.lower():
                    # If bounding box is available in node
                    box = node.get("box", {})
                    if box and "x" in box and "y" in box:
                        bx1 = int(box["x"])
                        by1 = int(box["y"])
                        bx2 = bx1 + int(box.get("width", 10))
                        by2 = by1 + int(box.get("height", 10))
                        cx = (bx1 + bx2) // 2
                        cy = (by1 + by2) // 2
                        results.append(TargetCandidate(
                            name=name,
                            bbox=(bx1, by1, bx2, by2),
                            confidence=0.96,
                            source="dom_accessibility",
                            safe_click_point=(cx, cy),
                            element_type=role or "dom_element",
                        ))
                for child in node.get("children", []):
                    _traverse(child)

            _traverse(snapshot)
        except Exception as e:
            logger.warning(f"Error querying DOM candidates: {e}")

        return results

    def _filter_and_disambiguate(
        self,
        query: str,
        candidates: List[TargetCandidate],
        avoid_targets: Optional[List[str]] = None,
    ) -> List[TargetCandidate]:
        """
        Disambiguate candidates.
        For example, if query is 'Download', do not pick 'Delete' even if nearby.
        If avoid_targets contains previously failed items, penalize or exclude them.
        """
        avoid_set = set(t.lower() for t in (avoid_targets or []))
        q_lower = query.lower()
        disambiguated: List[TargetCandidate] = []

        # Antonym / Confusable pairs
        dangerous_opposites = {
            "download": ["delete", "remove", "cancel", "clear"],
            "save": ["cancel", "discard", "delete"],
            "submit": ["cancel", "reset", "clear"],
            "yes": ["no", "cancel"],
            "accept": ["decline", "reject"],
            "login": ["register", "sign up", "forgot"],
        }

        unwanted_keywords = dangerous_opposites.get(q_lower, [])

        for c in candidates:
            c_name_lower = c.name.lower()

            # Rule 1: Check if candidate matches an opposite/confusable keyword
            if any(bad in c_name_lower and bad not in q_lower for bad in unwanted_keywords):
                logger.warning(f"TargetResolver: Rejected '{c.name}' because it conflicts with target '{query}'")
                continue

            # Rule 2: Check if candidate matches an avoid_target from past mistakes
            if c_name_lower in avoid_set:
                c.confidence -= 0.35
                logger.info(f"TargetResolver: Penalized '{c.name}' due to known mistake history")

            disambiguated.append(c)

        return disambiguated


# Global singleton
target_resolver = TargetResolver()
