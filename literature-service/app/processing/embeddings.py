from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import numpy as np

from ..dataset import latin_tokens


def collect_corpus_tokens_from_papers(papers: list[dict[str, Any]]) -> set[str]:
    tokens: set[str] = set()
    for paper in papers:
        if not isinstance(paper, dict):
            continue
        tokens.update(latin_tokens(paper.get("title", "")))
        tokens.update(latin_tokens(paper.get("abstract", "")))
        tokens.update(latin_tokens(paper.get("keywords", "")))
    return tokens


def build_glove_subset(
    *,
    input_path: Path,
    papers: list[dict[str, Any]],
    output_path: Path,
    min_length: int = 2,
) -> dict[str, int]:
    corpus_tokens = {
        token
        for token in collect_corpus_tokens_from_papers(papers)
        if len(token) >= min_length
    }
    found: dict[str, np.ndarray] = {}
    started = time.time()
    with input_path.open("r", encoding="utf-8", errors="ignore") as handle:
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
        raise ValueError("No GloVe vectors matched the corpus tokens")
    dimension = min(vector.size for vector in found.values())
    tokens = sorted(found)
    matrix = np.stack([found[token][:dimension] for token in tokens]).astype("float32")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        output_path,
        tokens=np.array(tokens, dtype="<U64"),
        vectors=matrix,
    )
    return {
        "tokens": len(tokens),
        "dimension": dimension,
        "seconds": int(time.time() - started),
    }
