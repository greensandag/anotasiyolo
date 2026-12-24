"""catatan lapangan dan pemilih frame otomatis

Revisi: 0007
Sebelumnya: 0006
"""

from alembic import op

revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute('ALTER TABLE video ADD COLUMN notes JSON')
    op.execute('ALTER TABLE video ADD COLUMN picked BOOLEAN NOT NULL DEFAULT 0')


def downgrade() -> None:
    raise NotImplementedError('Kembalikan dari file .bak di folder data')
