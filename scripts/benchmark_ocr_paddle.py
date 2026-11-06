"""PaddleOCR PP-StructureV3 — the candidate with structure recognition.

Writes the blocks it found (type, box, content) and the timing to a JSON file.
The models are downloaded on the first run.

PaddlePaddle has no wheel for Python 3.14, so this runs in its own
environment (see docs/transcription-model.md):

    uv venv --python 3.12 /tmp/ocrbench/venv_paddle
    uv pip install --python /tmp/ocrbench/venv_paddle/bin/python \
        paddleocr paddlepaddle "paddlex[ocr]==3.7.2"
    /tmp/ocrbench/venv_paddle/bin/python scripts/benchmark_ocr_paddle.py
"""

from __future__ import annotations

import json
import pathlib
import sys
import time

PAGES = ("page_report.png", "page_screen.png")
OUT = pathlib.Path("/tmp/ocrbench")


def _as_dict(result) -> dict:
    data = result.json if hasattr(result, "json") else result
    if isinstance(data, str):
        data = json.loads(data)
    return data.get("res", data)


def main() -> None:
    from paddleocr import PPStructureV3

    pipeline = PPStructureV3(enable_mkldnn=False, device="cpu")
    results = {}
    for page in PAGES:
        path = OUT / page
        start = time.perf_counter()
        output = list(pipeline.predict(str(path)))
        elapsed = time.perf_counter() - start
        blocks = []
        for result in output:
            data = _as_dict(result)
            for block in data.get("parsing_res_list") or []:
                blocks.append({
                    "type": block.get("block_label"),
                    "bbox": block.get("block_bbox"),
                    "content": str(block.get("block_content") or ""),
                })
        results[page] = {"seconds": round(elapsed, 3), "blocks": blocks}
        print(f"{page}: {elapsed:.2f}s, {len(blocks)} blocks")
    (OUT / "result_paddle.json").write_text(json.dumps(results, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    sys.exit(main())
