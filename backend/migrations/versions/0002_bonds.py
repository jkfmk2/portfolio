"""Explicit bond quotation metadata; existing unit prices remain unchanged."""
from alembic import op
import sqlalchemy as sa

revision = "0002_bonds"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("instruments", sa.Column("bond_kind", sa.String(20), nullable=True))
    op.add_column("instruments", sa.Column("quote_convention", sa.String(20), nullable=True))
    op.add_column("instruments", sa.Column("cusip", sa.String(9), nullable=True))
    op.add_column("instruments", sa.Column("day_count", sa.String(20), nullable=True))
    op.add_column("instruments", sa.Column("issue_quote", sa.Numeric(12, 6), nullable=True))


def downgrade():
    raise RuntimeError("Restore a backup instead of downgrading.")
