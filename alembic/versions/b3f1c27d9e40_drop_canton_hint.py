"""drop canton_hint

Revision ID: b3f1c27d9e40
Revises: 60e906b9a1dd
Create Date: 2026-12-01 14:33:32.396369

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b3f1c27d9e40'
down_revision: Union[str, Sequence[str], None] = '60e906b9a1dd'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.drop_column("companies", "canton_hint")


def downgrade() -> None:
    """Downgrade schema."""
    op.add_column("companies", sa.Column("canton_hint", sa.String(), nullable=True))
