"""initial schema — mirrors models.py (Phase 1)

Revision ID: 0001
"""
from alembic import op
import sqlalchemy as sa

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    # For Phase 1 the canonical schema lives in models.py; create_all keeps
    # SQLite demo and Postgres in sync. A hand-written migration history
    # should replace this once the schema stabilises.
    from always_on_agent.db import get_engine
    from always_on_agent.models import Base
    Base.metadata.create_all(bind=op.get_bind())


def downgrade():
    from always_on_agent.models import Base
    Base.metadata.drop_all(bind=op.get_bind())
