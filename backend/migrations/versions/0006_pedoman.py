"""pedoman, petak, dan uji ketahanan

Revisi: 0006
Sebelumnya: 0005
"""

from alembic import op

revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute('ALTER TABLE project ADD COLUMN guide VARCHAR')
    op.execute('ALTER TABLE project ADD COLUMN min_side INTEGER NOT NULL DEFAULT 0')
    op.execute('ALTER TABLE project ADD COLUMN splits JSON')
    op.execute('ALTER TABLE project ADD COLUMN splits_locked BOOLEAN NOT NULL DEFAULT 0')
    op.execute("ALTER TABLE label_class ADD COLUMN description VARCHAR NOT NULL DEFAULT ''")
    op.execute('ALTER TABLE video ADD COLUMN robustness BOOLEAN NOT NULL DEFAULT 0')


def downgrade() -> None:
    raise NotImplementedError('Kembalikan dari file .bak di folder data')
