from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

SUPPORT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SUPPORT_DIR))

from app.dataset import latin_tokens  # noqa: E402


def collect_corpus_tokens(papers_path: Path) -> set[str]:
    payload = json.loads(papers_path.read_text(encoding="utf-8-sig"))
    papers = payload.get("papers", []) if isinstance(payload, dict) else payload
    tokens: set[str] = set()
    for paper in papers:
        if not isinstance(paper, dict):
            continue
        tokens.update(latin_tokens(paper.get("title", "")))
        tokens.update(latin_tokens(paper.get("abstract", "")))
        tokens.update(latin_tokens(paper.get("keywords", "")))
    return tokens


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Extract only corpus-relevant GloVe vectors into a compact NPZ file."
    )
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--papers", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--min-length", type=int, default=2)
    args = parser.parse_args()

    corpus_tokens = {
        token
        for token in collect_corpus_tokens(args.papers)
        if len(token) >= args.min_length
    }
    found: dict[str, np.ndarray] = {}
    started = time.time()
    with args.input.open("r", encoding="utf-8", errors="ignore") as handle:
        for line_number, line in enumerate(handle, start=1):
            space = line.find(" ")
            if space <= 0:
                continue
            token = line[:space]
            if token not in corpus_tokens or token in found:
                continue
            try:
                vector = np.fromstring(line[space + 1 :], sep=" ", dtype=np.float32)
            except ValueError:
                continue
            if vector.size >= 50:
                found[token] = vector
            if line_number % 500_000 == 0:
                print(
                    f"scanned {line_number:,} lines, matched {len(found)} tokens",
                    flush=True,
                )
    if not found:
        raise SystemExit("No GloVe vectors matched the corpus tokens")
    dimension = min(vector.size for vector in found.values())
    tokens = sorted(found)
    matrix = np.stack([found[token][:dimension] for token in tokens]).astype("float32")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        args.output,
        tokens=np.array(tokens, dtype="<U64"),
        vectors=matrix,
    )
    elapsed = time.time() - started
    print(
        f"saved {len(tokens)} tokens x {dimension} dims to {args.output} in {elapsed:.1f}s"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
