"""Keep one transcript per language for each video.

Revision ID: 0003_transcript_languages
Revises: 0002_security_hardening
Create Date: 2026-12-21
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0003_transcript_languages"
down_revision = "0002_security_hardening"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("transcript_chunks") as batch:
        batch.add_column(sa.Column("language", sa.String(32), nullable=False, server_default=""))

    # Existing chunks belong to the language their video was loaded in.
    op.execute(
        "UPDATE transcript_chunks SET language = COALESCE("
        "(SELECT videos.language FROM videos WHERE videos.id = transcript_chunks.video_id), '')"
    )
    # Concurrent refreshes could have stored the same chunk twice; keep one copy.
    op.execute(
        "DELETE FROM transcript_chunks WHERE id NOT IN ("
        "SELECT keep_id FROM (SELECT MIN(id) AS keep_id FROM transcript_chunks GROUP BY video_id, language, chunk_index) AS kept)"
    )

    with op.batch_alter_table("transcript_chunks") as batch:
        batch.create_unique_constraint("uq_transcript_chunks_video_language_index", ["video_id", "language", "chunk_index"])


def downgrade() -> None:
    with op.batch_alter_table("transcript_chunks") as batch:
        batch.drop_constraint("uq_transcript_chunks_video_language_index", type_="unique")
        batch.drop_column("language")
