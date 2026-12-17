from __future__ import annotations

import argparse
import json
import logging
import os
from pathlib import Path

from ..config import Settings, get_settings
from ..database import LiteratureRepository
from ..dataset import LiteratureDataset
from .author_network import write_author_exports
from .embeddings import build_glove_subset
from .exports import export_all
from .snapshot import write_dataset_files

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(name)s - %(message)s",
)


def _load_dataset(
    settings: Settings,
    *,
    database_url: str,
) -> tuple[LiteratureDataset, str]:
    if database_url:
        repository = LiteratureRepository(database_url)
        if repository.ensure_schema():
            if repository.count_papers() == 0 and settings.papers_path.is_file():
                seed = LiteratureDataset(settings)
                repository.seed_from_dataset(seed)
                repository.update_topics_and_evolution(seed)
            if repository.count_papers() > 0:
                return LiteratureDataset(settings, snapshot=repository.load_snapshot()), "postgres"
    return LiteratureDataset(settings), "files"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="LitFlow offline processing and export CLI")
    parser.add_argument(
        "--mode",
        choices=("snapshot", "export", "authors", "glove", "all"),
        default="all",
        help="Operation to run (default: all = snapshot + export)",
    )
    parser.add_argument("--database-url", default="")
    parser.add_argument("--no-db", action="store_true")
    parser.add_argument("--output-dir", default="")
    parser.add_argument(
        "--glove-input",
        default="",
        help="Path to glove.6B.100d.txt (required for --mode glove)",
    )
    parser.add_argument(
        "--glove-output",
        default="",
        help="Output .npz path (default: data/processed/glove_subset.npz)",
    )
    args = parser.parse_args(argv)

    settings = get_settings()
    database_url = "" if args.no_db else (args.database_url or settings.database_url)
    output_dir = Path(args.output_dir).resolve() if args.output_dir else settings.export_dir
    dataset, storage = _load_dataset(settings, database_url=database_url)

    if args.mode == "glove":
        if not args.glove_input:
            parser.error("--glove-input is required with --mode glove")
        papers = [
            {
                "title": paper.title,
                "abstract": paper.abstract,
                "keywords": paper.keywords,
            }
            for paper in dataset.papers
        ]
        output_path = (
            Path(args.glove_output).resolve()
            if args.glove_output
            else settings.glove_subset_path
        )
        result = build_glove_subset(
            input_path=Path(args.glove_input).expanduser().resolve(),
            papers=papers,
            output_path=output_path,
        )
        print(json.dumps({"storage": storage, "glove": result}, ensure_ascii=False, indent=2))
        return 0

    result: dict[str, object] = {
        "storage": storage,
        "papers": len(dataset.papers),
    }
    if args.mode in {"snapshot", "all"}:
        write_dataset_files(settings, dataset)
        result["snapshot"] = str(settings.data_dir)
    if args.mode in {"export", "all"}:
        result["export"] = export_all(dataset, output_dir)
    if args.mode == "authors":
        result["authors"] = write_author_exports(dataset, output_dir)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
