"""图片 OCR：优先 PaddleOCR，Windows 环境回退到 RapidOCR。"""
from __future__ import annotations

import sys
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config

_ocr_failed = False


@lru_cache(maxsize=1)
def _get_ocr_engine():
    global _ocr_failed
    if _ocr_failed or not config.ENABLE_IMAGE_OCR:
        return None
    try:
        from paddleocr import PaddleOCR

        # 静默、中文
        return "paddle", PaddleOCR(use_angle_cls=True, lang="ch", show_log=False)
    except Exception:
        pass

    try:
        from rapidocr_onnxruntime import RapidOCR

        return "rapidocr", RapidOCR()
    except Exception as exc:  # noqa: BLE001
        print(f"[OCR] PaddleOCR/RapidOCR 均不可用，跳过图内文字识别: {exc}")
        _ocr_failed = True
        return None


def ocr_image(path: Path | str, *, max_chars: int = 300) -> str:
    """识别图片中的文字，失败返回空串。"""
    p = Path(path)
    if not p.is_file() or not config.ENABLE_IMAGE_OCR:
        return ""
    engine_info = _get_ocr_engine()
    if engine_info is None:
        return ""
    backend, engine = engine_info
    try:
        if backend == "paddle":
            result = engine.ocr(str(p), cls=True)
        else:
            result, _elapsed = engine(str(p))
    except Exception as exc:  # noqa: BLE001
        print(f"[OCR] 识别失败 {p.name}: {exc}")
        return ""

    lines: list[str] = []
    # PaddleOCR: [[box, (text, conf)]]；RapidOCR: [box, text, conf]。
    try:
        if not result:
            return ""
        if backend == "rapidocr":
            for item in result:
                if isinstance(item, (list, tuple)) and len(item) >= 2:
                    value = str(item[1]).strip()
                    if value:
                        lines.append(value)
            text = " ".join(lines).strip()
            return text[:max_chars]
        page = result[0] if isinstance(result, list) else result
        if page is None:
            return ""
        if isinstance(page, dict):
            texts = page.get("rec_texts") or []
            lines.extend(str(t).strip() for t in texts if str(t).strip())
        else:
            for item in page:
                if not item:
                    continue
                if isinstance(item, (list, tuple)) and len(item) >= 2:
                    txt = item[1][0] if isinstance(item[1], (list, tuple)) else item[1]
                    s = str(txt).strip()
                    if s:
                        lines.append(s)
    except Exception as exc:  # noqa: BLE001
        print(f"[OCR] 解析结果失败 {p.name}: {exc}")
        return ""

    text = " ".join(lines).strip()
    if len(text) > max_chars:
        text = text[:max_chars]
    return text
