#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "services/_shared"))
sys.path.insert(0, str(ROOT / "services/nex-eos"))

from nex_eos import SqlAlchemyEosOrganizationHistoryRepository

MIGRATION = "2579_eos_organization_history"


def run_backfill(database_url: str, *, tenant_id: str | None = None) -> dict[str, Any]:
    engine = create_engine(database_url, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            identity = connection.execute(
                text("SELECT current_database(), current_user")
            ).one()
            migration_applied = bool(
                connection.scalar(
                    text(
                        "SELECT EXISTS (SELECT 1 FROM schema_migrations "
                        "WHERE version = :version)"
                    ),
                    {"version": MIGRATION},
                )
            )
        if not migration_applied:
            raise RuntimeError(f"required migration is not applied: {MIGRATION}")
        repository = SqlAlchemyEosOrganizationHistoryRepository(
            sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
        )
        report = repository.backfill_current_projection(tenant_id=tenant_id)
        return {
            **report,
            "database_identity": {
                "database": str(identity[0]),
                "user": str(identity[1]),
            },
            "migration": MIGRATION,
        }
    finally:
        engine.dispose()


def summary_line(result: Mapping[str, Any]) -> str:
    counts = result["counts"]
    inserted = sum(int(value["inserted"]) for value in counts.values())
    replayed = sum(int(value["replayed"]) for value in counts.values())
    return (
        "mybee_w80_ca00ya4_organization_history_backfill=pass "
        f"inserted={inserted} replayed={replayed} "
        f"earliest={result['earliest_proven_at'] or 'none'}"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--database-url", default=os.environ.get("NEX_EOS_DATABASE_URL", "")
    )
    parser.add_argument("--tenant-id")
    parser.add_argument("--output")
    parser.add_argument("--summary", action="store_true")
    args = parser.parse_args(argv)
    if not args.database_url:
        parser.error("--database-url or NEX_EOS_DATABASE_URL is required")
    result = run_backfill(args.database_url, tenant_id=args.tenant_id)
    if args.output:
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(
            json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
    if args.summary:
        print(summary_line(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
