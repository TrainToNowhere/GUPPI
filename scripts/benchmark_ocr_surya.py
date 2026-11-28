"""Surya (0.14) — the classic line pipeline: detection, recognition, layout.

Writes the lines, the layout blocks and the timing to a JSON file.

Surya needs its own environment as well (see docs/transcription-model.md):

    uv venv --python 3.12 /tmp/ocrbench/venv_surya
    uv pip install --python /tmp/ocrbench/venv_surya/bin/python surya-ocr==0.14.3
    /tmp/ocrbench/venv_surya/bin/python scripts/benchmark_ocr_surya.py
"""

from __future__ import annotations

import json
import pathlib
import sys
import time

PAGES = ("page_report.png", "page_screen.png")
OUT = pathlib.Path("/tmp/ocrbench")


def main() -> None:
    from PIL import Image

    from surya.detection import DetectionPredictor
    from surya.layout import LayoutPredictor
    from surya.recognition import RecognitionPredictor

    det = DetectionPredictor()
    rec = RecognitionPredictor()
    layout = LayoutPredictor()

    results = {}
    for page in PAGES:
        path = OUT / page
        image = Image.open(path)
        start = time.perf_counter()
        predictions = rec([image], ["ocr_with_boxes"], det_predictor=det)[0]
        elapsed = time.perf_counter() - start

        lines = []
        for line in getattr(predictions, "text_lines", []) or []:
            boxes = getattr(line, "boxes", None)
            text = getattr(line, "text", "") or ""
            if not text:
                continue
            quad = getattr(line, "polygon", None)
            if quad is None and boxes:
                quad = boxes[0]
            if quad is None:
                continue
            xs = [float(p[0]) for p in quad]
            ys = [float(p[1]) for p in quad]
            lines.append({
                "text": text,
                "score": float(getattr(line, "confidence", 0.0) or 0.0),
                "box": [min(xs), min(ys), max(xs), max(ys)],
            })

        layout_start = time.perf_counter()
        layout_result = layout([image])[0]
        layout_seconds = time.perf_counter() - layout_start
        blocks = []
        for element in getattr(layout_result, "bboxes", []) or []:
            blocks.append({
                "type": getattr(element, "label", ""),
                "bbox": list(getattr(element, "bbox", [])),
            })

        results[page] = {
            "seconds": round(elapsed, 3),
            "layout_seconds": round(layout_seconds, 3),
            "lines": lines,
            "blocks": blocks,
        }
        print(f"{page}: {len(lines)} lines in {elapsed:.2f}s, {len(blocks)} layout blocks")
    (OUT / "result_surya.json").write_text(json.dumps(results, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    sys.exit(main())
