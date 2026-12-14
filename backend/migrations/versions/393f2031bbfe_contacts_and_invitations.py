"""contacts and invitations

Revision ID: 393f2031bbfe
Revises: e3ae762cbf2c
Create Date: 2026-12-14 01:33:58.200949
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '393f2031bbfe'
down_revision: Union[str, None] = 'e3ae762cbf2c'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'contact_invites',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('tenant_id', sa.String(length=36), nullable=False),
        sa.Column('inviter_principal_id', sa.String(length=36), nullable=False),
        sa.Column('token_hash', sa.String(length=64), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('used_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['inviter_principal_id'], ['principals.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('token_hash'),
    )
    op.create_index(op.f('ix_contact_invites_tenant_id'), 'contact_invites', ['tenant_id'], unique=False)

    op.create_table(
        'contact_requests',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('tenant_id', sa.String(length=36), nullable=False),
        sa.Column('from_principal_id', sa.String(length=36), nullable=False),
        sa.Column('to_principal_id', sa.String(length=36), nullable=False),
        sa.Column('status', sa.String(length=16), nullable=False),
        sa.Column('responded_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['from_principal_id'], ['principals.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['to_principal_id'], ['principals.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_contact_requests_tenant_id'), 'contact_requests', ['tenant_id'], unique=False)
    op.create_index(
        'uq_contact_request_pending',
        'contact_requests',
        ['tenant_id', 'from_principal_id', 'to_principal_id'],
        unique=True,
        postgresql_where=sa.text("status = 'pending'"),
    )

    # Key ids became globally unique (an agent-token impersonation fix). Existing
    # databases still carry the old (agent_id, key_id) constraint.
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint WHERE conname = 'uq_agent_credential_key_id'
            ) THEN
                ALTER TABLE agent_credentials DROP CONSTRAINT IF EXISTS uq_agent_key;
                ALTER TABLE agent_credentials
                    ADD CONSTRAINT uq_agent_credential_key_id UNIQUE (key_id);
            END IF;
        END
        $$;
        """
    )

    op.add_column('invitations', sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('push_subscriptions', sa.Column('session_id', sa.String(length=36), nullable=True))
    op.create_index(op.f('ix_push_subscriptions_session_id'), 'push_subscriptions', ['session_id'], unique=False)
    op.create_foreign_key(
        'fk_push_subscriptions_session_id',
        'push_subscriptions',
        'sessions',
        ['session_id'],
        ['id'],
        ondelete='SET NULL',
    )
    op.add_column(
        'tenants',
        sa.Column('contact_policy', sa.String(length=16), nullable=False, server_default='admin_only'),
    )


def downgrade() -> None:
    op.drop_column('tenants', 'contact_policy')
    op.drop_constraint('fk_push_subscriptions_session_id', 'push_subscriptions', type_='foreignkey')
    op.drop_index(op.f('ix_push_subscriptions_session_id'), table_name='push_subscriptions')
    op.drop_column('push_subscriptions', 'session_id')
    op.drop_column('invitations', 'revoked_at')
    op.execute("ALTER TABLE agent_credentials DROP CONSTRAINT IF EXISTS uq_agent_credential_key_id")
    op.execute(
        "ALTER TABLE agent_credentials ADD CONSTRAINT uq_agent_key UNIQUE (agent_id, key_id)"
    )
    op.drop_index('uq_contact_request_pending', table_name='contact_requests')
    op.drop_index(op.f('ix_contact_requests_tenant_id'), table_name='contact_requests')
    op.drop_table('contact_requests')
    op.drop_index(op.f('ix_contact_invites_tenant_id'), table_name='contact_invites')
    op.drop_table('contact_invites')
