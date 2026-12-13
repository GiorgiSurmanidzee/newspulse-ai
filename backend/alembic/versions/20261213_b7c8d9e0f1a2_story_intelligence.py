"""story intelligence: stories, members, analyses, clustering vectors, publishers

Expand-only: new tables and two nullable columns on `sources`. The deployed API
keeps working because it does not read any of them.

Revision ID: b7c8d9e0f1a2
Revises: a1b2c3d4e5f6
Create Date: 2026-12-13 11:14:55.138643
"""

from collections.abc import Sequence

import pgvector.sqlalchemy
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "b7c8d9e0f1a2"
down_revision: str | None = "a1b2c3d4e5f6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "article_cluster_vectors",
        sa.Column("article_id", sa.Integer(), nullable=False),
        sa.Column("embedding", pgvector.sqlalchemy.vector.VECTOR(dim=384), nullable=False),
        sa.Column("model", sa.String(length=160), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["article_id"],
            ["articles.id"],
            name=op.f("fk_article_cluster_vectors_article_id_articles"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("article_id", name=op.f("pk_article_cluster_vectors")),
    )
    op.create_table(
        "stories",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("first_published_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_published_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("article_count", sa.Integer(), nullable=False),
        sa.Column("source_count", sa.Integer(), nullable=False),
        sa.Column("centroid", pgvector.sqlalchemy.vector.VECTOR(dim=384), nullable=False),
        sa.Column("anchor", pgvector.sqlalchemy.vector.VECTOR(dim=384), nullable=False),
        sa.Column("representative_article_id", sa.Integer(), nullable=True),
        sa.Column("category", sa.String(length=32), nullable=True),
        sa.Column("member_fingerprint", sa.String(length=64), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["representative_article_id"],
            ["articles.id"],
            name=op.f("fk_stories_representative_article_id_articles"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_stories")),
    )
    op.create_index(
        "ix_stories_coverage", "stories", ["source_count", "last_published_at"], unique=False
    )
    op.create_index("ix_stories_last_published_at", "stories", ["last_published_at"], unique=False)
    op.create_table(
        "story_analyses",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("story_id", sa.Integer(), nullable=False),
        sa.Column("member_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("article_count", sa.Integer(), nullable=False),
        sa.Column("model_version", sa.String(length=160), nullable=True),
        sa.Column("prompt_version", sa.String(length=32), nullable=True),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("sources", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("checks", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column(
            "generated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["story_id"],
            ["stories.id"],
            name=op.f("fk_story_analyses_story_id_stories"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_story_analyses")),
        sa.UniqueConstraint(
            "story_id",
            "member_fingerprint",
            name=op.f("uq_story_analyses_story_id_member_fingerprint"),
        ),
    )
    op.create_index(
        "ix_story_analyses_story_generated",
        "story_analyses",
        ["story_id", "generated_at"],
        unique=False,
    )
    op.create_table(
        "story_articles",
        sa.Column("article_id", sa.Integer(), nullable=False),
        sa.Column("story_id", sa.Integer(), nullable=False),
        sa.Column("similarity", sa.Float(), nullable=False),
        sa.Column("anchor_similarity", sa.Float(), nullable=False),
        sa.Column("lexical_overlap", sa.Float(), nullable=False),
        sa.Column("score", sa.Float(), nullable=False),
        sa.Column("method", sa.String(length=16), nullable=False),
        sa.Column(
            "assigned_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["article_id"],
            ["articles.id"],
            name=op.f("fk_story_articles_article_id_articles"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["story_id"],
            ["stories.id"],
            name=op.f("fk_story_articles_story_id_stories"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("article_id", name=op.f("pk_story_articles")),
    )
    op.create_index("ix_story_articles_story_id", "story_articles", ["story_id"], unique=False)
    op.add_column("sources", sa.Column("publisher", sa.String(length=64), nullable=True))
    op.add_column("sources", sa.Column("publisher_name", sa.String(length=128), nullable=True))
    # Backfill publisher identity; the job seed keeps it current afterwards.
    op.execute(
        """
        UPDATE sources SET
          publisher = CASE
            WHEN slug LIKE 'ipn_%' THEN 'interpressnews.ge'
            WHEN slug LIKE 'geostat_%' THEN 'geostat.ge'
            WHEN slug = 'bm_ge' THEN 'bm.ge'
            WHEN slug = 'forbes_ge' THEN 'forbes.ge'
            ELSE slug END,
          publisher_name = CASE
            WHEN slug LIKE 'ipn_%' THEN 'Interpressnews'
            WHEN slug LIKE 'geostat_%' THEN 'Geostat'
            WHEN slug = 'bm_ge' THEN 'Business Media Georgia'
            ELSE name END
        """
    )
    # Default privileges already cover new tables; grant explicitly as a safety net
    # (only where the roles exist, e.g. not in a bare test database).
    tables = "article_cluster_vectors, stories, story_articles, story_analyses"
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'newspulse_ro') THEN
                GRANT SELECT ON {tables} TO newspulse_ro;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'newspulse_rw') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON {tables} TO newspulse_rw;
                GRANT USAGE, SELECT ON SEQUENCE stories_id_seq, story_analyses_id_seq
                    TO newspulse_rw;
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    op.drop_column("sources", "publisher_name")
    op.drop_column("sources", "publisher")
    op.drop_index("ix_story_articles_story_id", table_name="story_articles")
    op.drop_table("story_articles")
    op.drop_index("ix_story_analyses_story_generated", table_name="story_analyses")
    op.drop_table("story_analyses")
    op.drop_index("ix_stories_last_published_at", table_name="stories")
    op.drop_index("ix_stories_coverage", table_name="stories")
    op.drop_table("stories")
    op.drop_table("article_cluster_vectors")
