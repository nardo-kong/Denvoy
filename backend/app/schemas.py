from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal, Union

from email_validator import EmailNotValidError, validate_email
from pydantic import AfterValidator, BaseModel, Field, field_validator, model_validator


def _check_email(value: str) -> str:
    try:
        # Syntax only: no DNS lookup, and reserved test domains are allowed.
        return validate_email(value, check_deliverability=False, test_environment=True).normalized
    except EmailNotValidError as exc:
        raise ValueError(str(exc)) from None


Email = Annotated[str, AfterValidator(_check_email)]


class RedeemIn(BaseModel):
    token: str = Field(min_length=16, max_length=200)
    password: str = Field(min_length=12, max_length=256)
    display_name: str | None = Field(default=None, max_length=120)


class LoginIn(BaseModel):
    email: Email
    password: str = Field(min_length=1, max_length=256)
    device_label: str | None = Field(default=None, max_length=120)


class RegisterIn(BaseModel):
    email: Email
    password: str = Field(min_length=12, max_length=256)
    display_name: str = Field(min_length=1, max_length=120)
    device_label: str | None = Field(default=None, max_length=120)


class ResetIn(BaseModel):
    token: str = Field(min_length=16, max_length=200)
    new_password: str = Field(min_length=12, max_length=256)


class InvitationAcceptIn(BaseModel):
    token: str = Field(min_length=16, max_length=200)


class ContactInviteRedeemIn(BaseModel):
    token: str = Field(min_length=16, max_length=200)


class ContactPolicyIn(BaseModel):
    policy: Literal["admin_only", "mutual_invite"]


class MeOut(BaseModel):
    id: str
    email: str
    display_name: str
    is_platform_operator: bool


class TenantOut(BaseModel):
    id: str
    slug: str
    name: str
    role: str
    principal_id: str


class SessionOut(BaseModel):
    id: str
    device_label: str | None
    created_at: datetime
    last_seen_at: datetime
    current: bool


class ContactOut(BaseModel):
    principal_id: str
    kind: str
    display_name: str
    description: str | None = None


class ConversationOut(BaseModel):
    id: str
    kind: str
    title: str | None
    owner_principal_id: str
    members: list[dict[str, Any]] | None = None
    last_message: dict[str, Any] | None = None
    last_read_seq: int
    unread_count: int
    muted: bool
    archived: bool
    last_activity_at: datetime


class ConversationListOut(BaseModel):
    items: list[ConversationOut]
    next_cursor: str | None


class DirectCreateIn(BaseModel):
    kind: Literal["direct"] = "direct"
    peer_id: str


class GroupCreateIn(BaseModel):
    kind: Literal["group"] = "group"
    title: str = Field(min_length=1, max_length=80)
    member_ids: list[str] = Field(default_factory=list, max_length=49)


class ConversationCreateIn(BaseModel):
    kind: Literal["direct", "group"]
    peer_id: str | None = None
    title: str | None = Field(default=None, max_length=80)
    member_ids: list[str] = Field(default_factory=list, max_length=49)


class ConversationPatchIn(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=80)
    owner_principal_id: str | None = None


class MembersAddIn(BaseModel):
    principal_ids: list[str] = Field(min_length=1, max_length=49)


class TextContent(BaseModel):
    type: Literal["text"] = "text"
    version: Literal[1] = 1
    text: str = Field(min_length=1, max_length=8000)

    @field_validator("text")
    @classmethod
    def not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("message text must not be blank")
        return v


class CardTextBlock(BaseModel):
    type: Literal["text", "markdown"]
    text: str = Field(min_length=1, max_length=8000)

    @field_validator("text")
    @classmethod
    def not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("card text must not be blank")
        return v


class FactItem(BaseModel):
    label: str = Field(min_length=1, max_length=80)
    value: str = Field(min_length=1, max_length=1000)


class FactsBlock(BaseModel):
    type: Literal["facts"] = "facts"
    items: list[FactItem] = Field(min_length=1, max_length=40)


class SourceBlock(BaseModel):
    type: Literal["source"] = "source"
    title: str = Field(min_length=1, max_length=300)
    url: str = Field(min_length=1, max_length=2000)
    snippet: str | None = Field(default=None, max_length=1000)

    @field_validator("url")
    @classmethod
    def http_url(cls, v: str) -> str:
        from urllib.parse import urlparse

        parsed = urlparse(v.strip())
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError("source.url must be an http(s) URL")
        return v.strip()


class DividerBlock(BaseModel):
    type: Literal["divider"] = "divider"


class StatusBlock(BaseModel):
    type: Literal["status"] = "status"
    status: Literal["pending", "submitted", "completed", "failed", "expired"]
    label: str | None = Field(default=None, max_length=120)


class ActionButton(BaseModel):
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,39}$")
    label: str = Field(min_length=1, max_length=80)
    style: Literal["primary", "secondary", "danger"] = "secondary"
    value: dict[str, Any] = Field(default_factory=dict)
    expires_at: datetime | None = None

    @field_validator("value")
    @classmethod
    def small_value(cls, v: dict[str, Any]) -> dict[str, Any]:
        import json

        if len(json.dumps(v, ensure_ascii=False)) > 4000:
            raise ValueError("action value is too large")
        return v


class ActionsBlock(BaseModel):
    type: Literal["actions"] = "actions"
    actions: list[ActionButton] = Field(min_length=1, max_length=10)


CardBlock = Annotated[
    Union[CardTextBlock, FactsBlock, SourceBlock, DividerBlock, StatusBlock, ActionsBlock],
    Field(discriminator="type"),
]


class CardContent(BaseModel):
    type: Literal["card"] = "card"
    version: Literal[1] = 1
    title: str | None = Field(default=None, max_length=120)
    fallback_text: str = Field(min_length=1, max_length=2000)
    blocks: list[CardBlock] = Field(min_length=1, max_length=40)

    @model_validator(mode="after")
    def unique_action_ids(self) -> "CardContent":
        ids: list[str] = []
        actions = 0
        for block in self.blocks:
            if isinstance(block, ActionsBlock):
                actions += len(block.actions)
                ids.extend(a.id for a in block.actions)
        if actions > 10:
            raise ValueError("card has more than 10 actions")
        if len(ids) != len(set(ids)):
            raise ValueError("action ids must be unique within a card")
        if not self.fallback_text.strip():
            raise ValueError("fallback_text must not be blank")
        return self


MessageContent = Annotated[Union[TextContent, CardContent], Field(discriminator="type")]


class MentionIn(BaseModel):
    principal_id: str
    span_start: int | None = None
    span_end: int | None = None


class MessageIn(BaseModel):
    client_message_id: str = Field(min_length=8, max_length=64)
    content: MessageContent
    mentions: list[MentionIn] = Field(default_factory=list, max_length=50)
    reply_to_message_id: str | None = None


class ActionInvokeIn(BaseModel):
    client_action_id: str | None = Field(default=None, min_length=4, max_length=64)


class ActionStatusIn(BaseModel):
    actor_principal_id: str = Field(min_length=1, max_length=64)
    status: Literal["pending", "submitted", "completed", "failed", "expired"]
    result: dict[str, Any] = Field(default_factory=dict)


class ReadStateIn(BaseModel):
    last_read_seq: int = Field(ge=0)


class PreferencesIn(BaseModel):
    muted: bool | None = None
    archived: bool | None = None


class PushSubscribeIn(BaseModel):
    endpoint: str = Field(min_length=10, max_length=2000)
    keys: dict[str, str]
    device_id: str | None = Field(default=None, max_length=80)

    @field_validator("keys")
    @classmethod
    def keys_present(cls, v: dict[str, str]) -> dict[str, str]:
        if not v.get("p256dh") or not v.get("auth"):
            raise ValueError("keys.p256dh and keys.auth are required")
        return v


class PushTestIn(BaseModel):
    subscription_id: str | None = None


class InvitationCreateIn(BaseModel):
    email: Email
    role: Literal["admin", "member"] = "member"
    display_name: str | None = Field(default=None, max_length=120)


class InvitationOut(BaseModel):
    id: str
    email: str
    role: str
    expires_at: datetime
    token: str | None = None  # returned exactly once at creation


class MemberPatchIn(BaseModel):
    status: Literal["active", "disabled"] | None = None
    role: Literal["admin", "member"] | None = None


class PasswordResetCreateIn(BaseModel):
    email: Email


class ContactGrantIn(BaseModel):
    principal_a: str
    principal_b: str


class AgentCreateIn(BaseModel):
    slug: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{1,63}$")
    display_name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    callback_url: str | None = Field(default=None, max_length=500)
    allowed_conversation_types: str = Field(default="dm,group", pattern=r"^(dm|group)(,(dm|group))*$")


class AgentPatchIn(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    callback_url: str | None = Field(default=None, max_length=500)
    status: Literal["active", "disabled"] | None = None
    allowed_conversation_types: str | None = Field(default=None, pattern=r"^(dm|group)(,(dm|group))*$")


class CredentialOut(BaseModel):
    key_id: str
    secret: str | None = None
    scopes: list[str]
    webhook_secret: str | None = None


class AgentGrantIn(BaseModel):
    delivery_mode: Literal["observe_all", "mention_only"] = "mention_only"
    scopes: list[str] = Field(default_factory=lambda: ["messages:read", "messages:send"])


class IdentityLinkIn(BaseModel):
    human_principal_id: str
    external_subject_id: str = Field(min_length=1, max_length=200)


class ContextLinkIn(BaseModel):
    context_ref: str = Field(min_length=1, max_length=200)


class TenantCreateIn(BaseModel):
    slug: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{1,63}$")
    name: str = Field(min_length=1, max_length=200)
    admin_email: Email
    admin_display_name: str | None = Field(default=None, max_length=120)


class AgentSendIn(BaseModel):
    idempotency_key: str = Field(min_length=4, max_length=120)
    content: MessageContent
    reply_to_message_id: str | None = None


class WebhookRetryIn(BaseModel):
    pass
