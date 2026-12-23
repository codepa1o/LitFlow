from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from ..config import get_settings
from .config import load_rag_config
from .evaluation import evaluate_file
from .repository import RagRepository
from .service import RagService


def _print(payload: Any) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))


def _repository(settings) -> RagRepository:
    repository = RagRepository(
        settings.database_url,
        embedding_dim=settings.rag_embedding_dim,
    )
    if not settings.database_url:
        raise RuntimeError("DATABASE_URL is required")
    if not repository.ensure_schema():
        raise RuntimeError(repository.last_error or "RAG storage unavailable")
    return repository


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="LitFlow RAG operations")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status", help="查看全部 RAG 文档与任务状态")

    index_parser = sub.add_parser("index", help="为指定论文创建索引任务")
    index_parser.add_argument("paper_ids", nargs="+")
    index_parser.add_argument("--reindex", action="store_true")

    delete_parser = sub.add_parser("delete", help="删除指定论文的 RAG 索引")
    delete_parser.add_argument("paper_id")

    retrieve_parser = sub.add_parser("retrieve", help="检索并输出证据片段")
    retrieve_parser.add_argument("query")
    retrieve_parser.add_argument("--paper-id", action="append", default=[])
    retrieve_parser.add_argument("--limit", type=int, default=6)
    retrieve_parser.add_argument("--no-rerank", action="store_true")
    retrieve_parser.add_argument("--viewer-user-id")
    retrieve_parser.add_argument(
        "--scope",
        choices=("personal", "public"),
        default="personal",
    )

    evaluate_parser = sub.add_parser("evaluate", help="运行 JSONL 检索评测")
    evaluate_parser.add_argument("dataset")
    evaluate_parser.add_argument("--limit", type=int, default=6)
    evaluate_parser.add_argument("--no-rerank", action="store_true")
    evaluate_parser.add_argument("--viewer-user-id")

    args = parser.parse_args(argv)
    settings = get_settings()
    config = load_rag_config(settings)
    repository = _repository(settings)
    service = RagService(config, repository)

    if args.command == "status":
        _print(service.status(None))
        return 0
    if args.command == "index":
        _print(
            service.enqueue(
                list(args.paper_ids),
                reindex=bool(args.reindex),
            )
        )
        return 0
    if args.command == "delete":
        _print(service.delete_document(args.paper_id))
        return 0
    if args.command == "retrieve":
        paper_ids = list(args.paper_id) or repository.all_known_paper_ids()
        _print(
            service.retrieve(
                args.query,
                paper_ids,
                limit=args.limit,
                rerank=False if args.no_rerank else None,
                scope=args.scope,
                viewer_user_id=args.viewer_user_id,
            )
        )
        return 0
    if args.command == "evaluate":
        _print(
            evaluate_file(
                config,
                repository,
                Path(args.dataset),
                limit=args.limit,
                rerank=False if args.no_rerank else None,
                viewer_user_id=args.viewer_user_id,
            )
        )
        return 0
    raise RuntimeError(f"Unknown command: {args.command}")


if __name__ == "__main__":
    raise SystemExit(main())
