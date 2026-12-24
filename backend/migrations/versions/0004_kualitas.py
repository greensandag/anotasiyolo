"""kualitas gambar

Revisi: 0004
Sebelumnya: 0003
"""

from alembic import op

revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE project ADD COLUMN dark_below FLOAT NOT NULL DEFAULT '90.0'")
    op.execute("ALTER TABLE project ADD COLUMN blur_above FLOAT NOT NULL DEFAULT '0.55'")
    op.execute('ALTER TABLE image ADD COLUMN brightness FLOAT')
    op.execute('ALTER TABLE image ADD COLUMN blur FLOAT')


def downgrade() -> None:
    raise NotImplementedError('Kembalikan dari file .bak di folder data')
