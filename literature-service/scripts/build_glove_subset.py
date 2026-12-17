from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

SUPPORT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SUPPORT_DIR))

from app.processing.embeddings import build_glove_subset  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Extract only corpus-relevant GloVe vectors into a compact NPZ file."
    )
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--papers", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--min-length", type=int, default=2)
    args = parser.parse_args()
    payload = json.loads(args.papers.read_text(encoding="utf-8-sig"))
    papers = payload.get("papers", []) if isinstance(payload, dict) else payload
    result = build_glove_subset(
        input_path=args.input,
        papers=papers,
        output_path=args.output,
        min_length=args.min_length,
    )
    print(
        f"saved {result['tokens']} tokens x {result['dimension']} dims "
        f"to {args.output} in {result['seconds']}s"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
