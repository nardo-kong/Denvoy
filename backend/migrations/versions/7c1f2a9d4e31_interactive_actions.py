"""interactive card action invocations

Revision ID: 7c1f2a9d4e31
Revises: 393f2031bbfe
Create Date: 2026-12-16
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = '7c1f2a9d4e31'
down_revision: Union[str, None] = '393f2031bbfe'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'message_action_invocations',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('tenant_id', sa.String(length=36), nullable=False),
        sa.Column('conversation_id', sa.String(length=36), nullable=False),
        sa.Column('message_id', sa.String(length=36), nullable=False),
        sa.Column('action_id', sa.String(length=40), nullable=False),
        sa.Column('actor_principal_id', sa.String(length=36), nullable=False),
        sa.Column('client_action_id', sa.String(length=64), nullable=True),
        sa.Column('status', sa.String(length=16), nullable=False, server_default='submitted'),
        sa.Column('result_json', postgresql.JSONB(), nullable=False, server_default='{}'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['actor_principal_id'], ['principals.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['conversation_id'], ['conversations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['message_id'], ['messages.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('message_id', 'action_id', 'actor_principal_id', name='uq_message_action_actor'),
    )
    op.create_index('ix_message_action_invocations_tenant_id', 'message_action_invocations', ['tenant_id'])
    op.create_index('ix_message_action_invocations_message_id', 'message_action_invocations', ['message_id'])
    op.create_index('ix_message_action_message', 'message_action_invocations', ['message_id', 'action_id'])


def downgrade() -> None:
    op.drop_index('ix_message_action_message', table_name='message_action_invocations')
    op.drop_index('ix_message_action_invocations_message_id', table_name='message_action_invocations')
    op.drop_index('ix_message_action_invocations_tenant_id', table_name='message_action_invocations')
    op.drop_table('message_action_invocations')
