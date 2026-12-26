"""Refresh an explicitly configured file source on the library host."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path
import re
import sys
from uuid import uuid4

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from benchwarmer.config import BenchwarmerSettings, ConfigurationError
from benchwarmer.db import create_engine, create_session_factory, current_revision
from benchwarmer.models import Source
from benchwarmer.services.imports import (
    IMPORTABLE_KINDS,
    ImportRequestError,
    SourceNotFound,
    resolve_import_path,
    run_file_import,
)
from benchwarmer.sqlite_runtime import require_wal_safe_sqlite


def _prepare_source(
    session: Session, *, source_id: str, kind: str, label: str | None
) -> None:
    with session.begin():
        source = session.get(Source, source_id)
        if source is not None:
            if source.kind != kind:
                raise ImportRequestError("the source ID belongs to a different kind")
            if label is not None and source.display_name != label:
                raise ImportRequestError("the source ID already has a different label")
        elif label is not None:
            session.add(
                Source(
                    id=source_id, kind=kind, scope_id=uuid4().hex, display_name=label
                )
            )
        else:
            raise SourceNotFound


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=IMPORTABLE_KINDS)
    parser.add_argument("--source", required=True, help="stable source ID")
    parser.add_argument("--path", type=Path, help="file or directory on this host")
    parser.add_argument("--register", metavar="LABEL", help="register a new source")
    args = parser.parse_args(argv)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", args.source):
        parser.error(
            "--source must be a short ID using letters, digits, dots, hyphens, or underscores"
        )
    if args.register is not None and not 1 <= len(args.register.strip()) <= 255:
        parser.error("--register requires a nonblank label up to 255 characters")
    if args.path is None and args.kind != "pi":
        parser.error("ChatGPT refresh requires --path to the export")

    try:
        path = (
            Path.home() / ".pi/agent/sessions"
            if args.path is None
            else args.path.expanduser().absolute()
        )
        settings = BenchwarmerSettings.from_environment()
        resolve_import_path(settings, str(path))
        require_wal_safe_sqlite()
        if not settings.database_path.is_file():
            raise ImportRequestError(
                "library database missing; run uv run alembic upgrade head"
            )
        engine = create_engine(settings)
        try:
            if current_revision(engine) is None:
                raise ImportRequestError(
                    "library database not migrated; run uv run alembic upgrade head"
                )
            with create_session_factory(engine)() as session:
                _prepare_source(
                    session,
                    source_id=args.source,
                    kind=args.kind,
                    label=args.register.strip() if args.register is not None else None,
                )
                run = run_file_import(
                    settings, session, source_id=args.source, raw_path=str(path)
                )
        finally:
            engine.dispose()
    except SourceNotFound:
        print(
            "Refresh failed: source not found; add --register LABEL on first use.",
            file=sys.stderr,
        )
        return 1
    except (ConfigurationError, ImportRequestError) as error:
        print(f"Refresh failed: {error}.", file=sys.stderr)
        return 1
    except (OSError, SQLAlchemyError, RuntimeError, ValueError):
        print(
            "Refresh failed: could not read the source or update the library. "
            "Check paths, migrations, and the pinned Python runtime.",
            file=sys.stderr,
        )
        return 1

    if run.outcome == "failed":
        print(
            "Refresh failed: the importer rejected this observation. "
            "See the library's Sources page for details.",
            file=sys.stderr,
        )
        return 1
    print(
        f"{run.outcome}: {run.conversations} conversations observed, "
        f"{run.revisions} new revisions, {run.snapshots} new snapshots"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
