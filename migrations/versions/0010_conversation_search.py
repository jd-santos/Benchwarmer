"""Backfill a contentless trigram index for normalized revisions.

Revision ID: 0010
Revises: 0009
"""

from collections.abc import Sequence

from alembic import context, op
from alembic.util import CommandError

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Backfill and maintain search postings in the same transaction as revisions."""
    if context.is_offline_mode():
        raise CommandError(
            "Migration 0010 requires Benchwarmer's SQLite search function. "
            "Run `uv run alembic upgrade head` without --sql."
        )
    # SQLite's legacy transaction mode does not start a transaction for DDL.
    # A savepoint also works when the caller already has a transaction.
    op.execute("SAVEPOINT conversation_search_migration")
    op.execute("""
        CREATE VIRTUAL TABLE conversation_search USING fts5(
            body, content='', contentless_delete=1,
            tokenize='trigram case_sensitive 1'
        )
    """)
    op.execute("""
        CREATE TABLE conversation_search_keys (
            search_id INTEGER PRIMARY KEY,
            revision_id TEXT NOT NULL UNIQUE
        )
    """)
    op.execute("""
        INSERT INTO conversation_search_keys(revision_id)
        SELECT id FROM conversation_revisions
    """)
    op.execute("""
        INSERT INTO conversation_search(rowid, body)
        SELECT search_id, benchwarmer_search_body_v1(document)
        FROM conversation_revisions JOIN conversation_search_keys ON revision_id = id
    """)
    op.execute("""
        CREATE TRIGGER conversation_search_insert AFTER INSERT ON conversation_revisions
        BEGIN
            INSERT INTO conversation_search_keys(revision_id) VALUES (new.id);
            INSERT INTO conversation_search(rowid, body)
            SELECT search_id, benchwarmer_search_body_v1(new.document)
            FROM conversation_search_keys WHERE revision_id = new.id;
        END
    """)
    op.execute("""
        CREATE TRIGGER conversation_search_delete AFTER DELETE ON conversation_revisions
        BEGIN
            DELETE FROM conversation_search WHERE rowid = (
                SELECT search_id FROM conversation_search_keys WHERE revision_id = old.id
            );
            DELETE FROM conversation_search_keys WHERE revision_id = old.id;
        END
    """)
    op.execute("""
        CREATE TRIGGER conversation_search_update
        AFTER UPDATE OF document, id ON conversation_revisions
        BEGIN
            UPDATE conversation_search_keys SET revision_id = new.id WHERE revision_id = old.id;
            UPDATE conversation_search SET body = benchwarmer_search_body_v1(new.document)
            WHERE rowid = (
                SELECT search_id FROM conversation_search_keys WHERE revision_id = new.id
            );
        END
    """)
    # Keep the savepoint open until Alembic commits the index and version stamp together.


def downgrade() -> None:
    """Drop derived search data without changing revisions."""
    op.execute("SAVEPOINT conversation_search_migration")
    op.execute("DROP TRIGGER conversation_search_update")
    op.execute("DROP TRIGGER conversation_search_delete")
    op.execute("DROP TRIGGER conversation_search_insert")
    op.execute("DROP TABLE conversation_search")
    op.execute("DROP TABLE conversation_search_keys")
