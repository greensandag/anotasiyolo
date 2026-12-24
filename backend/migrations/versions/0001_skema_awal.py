"""skema awal

Revisi: 0001
Sebelumnya: 
"""

import sqlalchemy as sa
from alembic import op

revision = '0001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('project',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(), nullable=False),
    sa.Column('task', sa.String(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.CheckConstraint("task IN ('detect', 'segment', 'semantic', 'pose', 'obb', 'classify')", name='ck_project_task'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('name')
    )
    op.create_table('image',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('project_id', sa.Integer(), nullable=False),
    sa.Column('file_name', sa.String(), nullable=False),
    sa.Column('stored_path', sa.String(), nullable=False),
    sa.Column('sha256', sa.String(), nullable=False),
    sa.Column('width', sa.Integer(), nullable=False),
    sa.Column('height', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.CheckConstraint("status IN ('unannotated', 'in_progress', 'needs_review', 'done', 'no_objects')", name='ck_image_status'),
    sa.CheckConstraint('width > 0 AND height > 0', name='ck_image_size'),
    sa.ForeignKeyConstraint(['project_id'], ['project.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('project_id', 'sha256', name='uq_image_sha256')
    )
    with op.batch_alter_table('image', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_image_project_id'), ['project_id'], unique=False)
        batch_op.create_index('ix_image_project_status', ['project_id', 'status'], unique=False)

    op.create_table('label_class',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('project_id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(), nullable=False),
    sa.Column('color', sa.String(), nullable=False),
    sa.Column('position', sa.Integer(), nullable=False),
    sa.CheckConstraint('position >= 0', name='ck_label_class_position'),
    sa.ForeignKeyConstraint(['project_id'], ['project.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('project_id', 'name', name='uq_label_class_name')
    )
    with op.batch_alter_table('label_class', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_label_class_project_id'), ['project_id'], unique=False)

    op.create_table('annotation',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('image_id', sa.Integer(), nullable=False),
    sa.Column('class_id', sa.Integer(), nullable=False),
    sa.Column('geometry', sa.JSON(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['class_id'], ['label_class.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['image_id'], ['image.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('annotation', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_annotation_class_id'), ['class_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_annotation_image_id'), ['image_id'], unique=False)



def downgrade() -> None:
    with op.batch_alter_table('annotation', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_annotation_image_id'))
        batch_op.drop_index(batch_op.f('ix_annotation_class_id'))

    op.drop_table('annotation')
    with op.batch_alter_table('label_class', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_label_class_project_id'))

    op.drop_table('label_class')
    with op.batch_alter_table('image', schema=None) as batch_op:
        batch_op.drop_index('ix_image_project_status')
        batch_op.drop_index(batch_op.f('ix_image_project_id'))

    op.drop_table('image')
    op.drop_table('project')
