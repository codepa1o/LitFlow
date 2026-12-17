from __future__ import annotations

import argparse
import json
import logging
import os

from ..config import get_settings
from ..database import LiteratureRepository
from ..dataset import LiteratureDataset
from .pipeline import IngestionPipeline, default_ingest_params, rebuild_derivatives

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(name)s - %(message)s",
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="LitFlow Python literature ingestion pipeline")
    parser.add_argument(
        "--sources",
        default="",
        help="comma separated: arxiv,openalex,crossref,zenodo,figshare,pubmed,semantic_scholar",
    )
    parser.add_argument("--queries", default="", help="queries separated by '|'")
    parser.add_argument("--per-query-limit", type=int, default=0)
    parser.add_argument("--max-results", type=int, default=0)
    parser.add_argument("--database-url", default="")
    parser.add_argument("--no-db", action="store_true")
    parser.add_argument("--rebuild-only", action="store_true")
    args = parser.parse_args(argv)
    settings = get_settings()
    database_url = "" if args.no_db else (args.database_url or settings.database_url)
    repository: LiteratureRepository | None = None
    if database_url:
        repository = LiteratureRepository(database_url)
        repository.ensure_schema()
        if repository.available and repository.count_papers() == 0:
            seed_dataset = LiteratureDataset(settings)
            repository.seed_from_dataset(seed_dataset)
    if args.rebuild_only:
        if repository is not None and repository.available:
            result = rebuild_derivatives(settings, repository)
        else:
            dataset = LiteratureDataset(settings)
            from ..processing.snapshot import write_dataset_files

            write_dataset_files(settings, dataset)
            result = {"papers": len(dataset.papers)}
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    params = default_ingest_params(settings)
    pipeline = IngestionPipeline(
        settings,
        repository=repository if repository is not None and repository.available else None,
    )
    result = pipeline.run(
        sources=[item.strip() for item in args.sources.split(",") if item.strip()] or None,
        queries=[item.strip() for item in args.queries.split("|") if item.strip()] or None,
        per_query_limit=args.per_query_limit or None,
        max_results=args.max_results or None,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
