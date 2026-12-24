"""area abaikan, sisir, ragu, dan uji konsistensi

Revisi: 0005
Sebelumnya: 0004
"""

import sqlalchemy as sa
from alembic import op

revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute('ALTER TABLE video ADD COLUMN ignore_areas JSON')
    op.execute('ALTER TABLE image ADD COLUMN ignore_areas JSON')
    op.execute('ALTER TABLE image ADD COLUMN scan JSON')
    op.execute('ALTER TABLE annotation ADD COLUMN uncertain BOOLEAN NOT NULL DEFAULT 0')
    op.create_table(
        'relabel',
        sa.Column('id', sa.Integer(), primary_key=True, nullable=False),
        sa.Column(
            'project_id', sa.Integer(), sa.ForeignKey('project.id', ondelete='CASCADE'), nullable=False),
        sa.Column('image_id', sa.Integer(), sa.ForeignKey('image.id', ondelete='CASCADE'), nullable=False),
        sa.Column('round', sa.Integer(), nullable=False),
        sa.Column('annotator', sa.String(), nullable=False),
        sa.Column('original', sa.JSON(), nullable=False),
        sa.Column('boxes', sa.JSON(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('round', 'image_id', name='uq_relabel_round_image'),
    )
    op.create_index('ix_relabel_project_id', 'relabel', ['project_id'])
    op.create_index('ix_relabel_image_id', 'relabel', ['image_id'])


def downgrade() -> None:
    raise NotImplementedError('Kembalikan dari file .bak di folder data')
