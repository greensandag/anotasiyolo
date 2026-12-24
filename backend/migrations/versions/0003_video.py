"""video

Revisi: 0003
Sebelumnya: 0002
"""

import sqlalchemy as sa
from alembic import op

revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'video',
        sa.Column('id', sa.Integer(), primary_key=True, nullable=False),
        sa.Column(
            'project_id', sa.Integer(), sa.ForeignKey('project.id', ondelete='CASCADE'), nullable=False
        ),
        sa.Column('file_name', sa.String(), nullable=False),
        sa.Column('stored_path', sa.String(), nullable=False),
        sa.Column('sha256', sa.String(), nullable=False),
        sa.Column('width', sa.Integer(), nullable=False),
        sa.Column('height', sa.Integer(), nullable=False),
        sa.Column('duration_ms', sa.Float(), nullable=False),
        sa.Column('source_fps', sa.Float(), nullable=False),
        sa.Column('frame_bytes', sa.Integer(), nullable=False),
        sa.Column('sample_fps', sa.Float(), nullable=True),
        sa.Column('split_group', sa.String(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('project_id', 'sha256', name='uq_video_sha256'),
    )
    op.create_index('ix_video_project_id', 'video', ['project_id'])
    # ALTER TABLE langsung, bukan mode batch: mode batch membuat ulang tabel dan
    # menghilangkan CHECK, karena Alembic tidak membacanya dari SQLite.
    op.execute('ALTER TABLE image ADD COLUMN video_id INTEGER REFERENCES video(id) ON DELETE CASCADE')
    op.execute('ALTER TABLE image ADD COLUMN frame_number INTEGER')
    op.execute('ALTER TABLE image ADD COLUMN timestamp_ms FLOAT')
    op.execute('ALTER TABLE image ADD COLUMN split_group VARCHAR')
    op.create_index('ix_image_video_id', 'image', ['video_id'])
    op.execute('ALTER TABLE annotation ADD COLUMN track INTEGER')
    op.execute('ALTER TABLE annotation ADD COLUMN is_keyframe BOOLEAN NOT NULL DEFAULT 1')
    op.execute('ALTER TABLE annotation ADD COLUMN ends BOOLEAN NOT NULL DEFAULT 0')
    op.create_index('ix_annotation_track', 'annotation', ['track'])


def downgrade() -> None:
    raise NotImplementedError('Kembalikan dari file .bak di folder data')
