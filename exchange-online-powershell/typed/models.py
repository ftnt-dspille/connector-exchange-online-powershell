"""Pydantic models for every Exchange Online operation: the input a playbook sends and the output it gets back.

``OPERATION_MODELS`` maps each operation to ``(InputModel, OutputModel)``. The input models are the connector's only
input validation: ``operations.py`` turns a call into one of them and sends its camelCase form to PowerShell as data.
Field names are the parameter names in info.json; their descriptions and the output schemas there are generated from
this file (``tools/sync_info.py``).

Output models describe what Exchange returned in the recordings (``tests/mockpack/pwsh/cases``). Every output field is
optional, because PowerShell leaves out what a mailbox does not have, and unknown fields are kept.
"""
import re
from datetime import datetime, timedelta, timezone
from typing import Any, List, Literal, Optional, Union

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field, model_validator
from pydantic.alias_generators import to_camel
from typing_extensions import Annotated

EMAIL_RE = r"^[A-Za-z0-9._%+\-']+@[A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}$"
ALIAS_RE = r'^[A-Za-z0-9][A-Za-z0-9._\-]{0,63}$'
DOMAIN_RE = r'^(?=.{1,253}$)([A-Za-z0-9]([A-Za-z0-9\-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,}$'
GUID_RE = r'^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$'
QUARANTINE_ID_RE = r'^[0-9A-Fa-f\-]{36}(\\[0-9A-Fa-f\-]{36})?$'
MESSAGE_ID_RE = r'^<?[^\s<>]{1,512}>?$'
OPERATION_NAME_RE = r'^[A-Za-z0-9\-]{1,64}$'
CONTROL_RE = r'[\x00-\x1f\x7f]'
UTC_FORMAT = '%Y-%m-%dT%H:%M:%SZ'


# --- input types --------------------------------------------------------------------------------------------------

def _printable(limit):
    def check(value):
        value = value.strip()
        if not value or len(value) > limit or re.search(CONTROL_RE, value):
            raise ValueError('must be 1 to {} printable characters'.format(limit))
        return value
    return check


def _matches(message, *patterns):
    def check(value):
        if not any(re.match(p, value) for p in patterns):
            raise ValueError('{}: {!r}'.format(message, value))
        return value
    return check


def _utc(value):
    try:
        parsed = value if isinstance(value, datetime) else datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except ValueError:
        raise ValueError('must be an ISO 8601 date and time, for example 2026-12-01T00:00:00Z')
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).strftime(UTC_FORMAT)


def _list(value):
    """A list, or the comma-separated text a playbook's text field holds."""
    return [part.strip() for part in value.split(',') if part.strip()] if isinstance(value, str) else value


def _whole(value):
    if isinstance(value, str) and re.match(r'^\s*\d{1,9}\s*$', value):
        return int(value)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError('must be a whole number')
    return value


def _flag(value):
    value = {'true': True, 'false': False}.get(value.strip().lower(), value) if isinstance(value, str) else value
    if not isinstance(value, bool):
        raise ValueError('must be true or false')
    return value


Text = Annotated[str, AfterValidator(_printable(256))]
Email = Annotated[str, AfterValidator(_printable(320)), AfterValidator(_matches('must be an email address', EMAIL_RE))]
MailboxId = Annotated[str, AfterValidator(_printable(320)), AfterValidator(
    _matches('must be an email address, an alias or a GUID', EMAIL_RE, GUID_RE, ALIAS_RE))]
QuarantineId = Annotated[str, AfterValidator(_printable(80)), AfterValidator(
    _matches('must be a quarantine message identity (GUID or GUID\\GUID)', QUARANTINE_ID_RE, GUID_RE))]
MessageId = Annotated[str, AfterValidator(_printable(512)), AfterValidator(
    _matches('must be an internet message id without spaces', MESSAGE_ID_RE))]
Domain = Annotated[str, AfterValidator(_printable(253)), AfterValidator(str.lower), AfterValidator(
    _matches('must be a domain name', DOMAIN_RE))]
AuditOperation = Annotated[str, AfterValidator(_matches('has an invalid operation name', OPERATION_NAME_RE))]
UtcTime = Annotated[str, BeforeValidator(_utc)]
Whole = Annotated[int, BeforeValidator(_whole)]
Flag = Annotated[bool, BeforeValidator(_flag)]
Permission = Literal['FullAccess', 'SendAs', 'SendOnBehalf']


class _In(BaseModel):
    """Input base: an empty value counts as not given, an unknown name is refused, the dump is what PowerShell reads."""
    model_config = ConfigDict(extra='forbid', populate_by_name=True, alias_generator=to_camel)

    @model_validator(mode='before')
    @classmethod
    def _drop_empty(cls, values):
        return {k: v for k, v in values.items() if v is not None and v != ''} if isinstance(values, dict) else values


class _Window(_In):
    """A start and end date: both or neither. Neither means the last `_default_days`."""
    _default_days = 7
    _max_days = 30
    _label = 'Searches'
    start_date: Optional[UtcTime] = Field(None, description='Start of the window, ISO 8601 (UTC when no offset is given). Give both dates or neither.')
    end_date: Optional[UtcTime] = Field(None, description='End of the window, ISO 8601 (UTC when no offset is given). Give both dates or neither.')

    @model_validator(mode='after')
    def _check_window(self):
        if not self.start_date and not self.end_date:
            end = datetime.now(timezone.utc)
            self.start_date, self.end_date = (end - timedelta(days=self._default_days)).strftime(UTC_FORMAT), end.strftime(UTC_FORMAT)
        elif not self.start_date or not self.end_date:
            raise ValueError('Give both start and end, or neither')
        start, end = (datetime.strptime(d, UTC_FORMAT) for d in (self.start_date, self.end_date))
        if end <= start:
            raise ValueError('end must be after start')
        if end - start > timedelta(days=self._max_days):
            raise ValueError('{} searches cover at most {} days'.format(self._label, self._max_days))
        return self


MAILBOX = 'Mailbox: email address, alias or GUID.'
SIZE = 'Largest number of rows to return.'


class MailboxInput(_In):
    identity: MailboxId = Field(description=MAILBOX)


class GetMailboxInput(_In):
    identity: Optional[MailboxId] = Field(None, description=MAILBOX + ' Empty lists mailboxes.')
    result_size: Whole = Field(50, ge=1, le=1000, description=SIZE + ' Used when Identity is empty.')


class MailboxPermissionInput(MailboxInput):
    trustee: MailboxId = Field(description='Who gets or loses the permission: email address, alias or GUID.')
    permission: Permission = Field(description='FullAccess (open the mailbox), SendAs (send as the mailbox) or SendOnBehalf.')


class GetInboxRulesInput(MailboxInput):
    include_hidden: Flag = Field(False, description='Also return hidden rules, which mail clients do not show.')


class InboxRuleInput(MailboxInput):
    rule: Text = Field(description='Name or identity of the inbox rule, as Get inbox rules returns it.')


class GetTransportRulesInput(_In):
    rule: Optional[Text] = Field(None, description='Name or identity of one mail flow rule. Empty returns all rules.')


class SetTransportRuleInput(_In):
    rule: Text = Field(description='Name or identity of the mail flow rule.')
    enabled: Flag = Field(description='True enables the rule, false disables it.')


class MessageTraceInput(_Window):
    _default_days = 2
    _max_days = 10
    _label = 'Message trace'
    sender: Optional[Email] = Field(None, description='Sender email address. Give a sender, a recipient or a message id.')
    recipient: Optional[Email] = Field(None, description='Recipient email address.')
    message_id: Optional[MessageId] = Field(None, description='Internet message id (the Message-ID header).')
    result_size: Whole = Field(50, ge=1, le=1000, description=SIZE)

    @model_validator(mode='after')
    def _check_filter(self):
        if not (self.sender or self.recipient or self.message_id):
            raise ValueError('Give a sender, a recipient or a message id')
        return self


class GetQuarantineInput(_Window):
    _label = 'Quarantine'
    sender: Optional[Email] = Field(None, description='Only messages from this email address.')
    recipient: Optional[Email] = Field(None, description='Only messages to this email address.')
    result_size: Whole = Field(50, ge=1, le=1000, description=SIZE)


class QuarantineMessageInput(_In):
    identity: QuarantineId = Field(description='Identity of the quarantined message, as Get quarantined messages returns it.')


class GetGroupsInput(_In):
    group: Optional[Text] = Field(None, description='Name or email address of one group. Empty lists groups.')
    result_size: Whole = Field(50, ge=1, le=1000, description=SIZE + ' Used when Group is empty.')


class GroupInput(_In):
    group: Text = Field(description='Name or email address of the distribution group.')


class GroupMemberInput(GroupInput):
    member: Email = Field(description='Email address of the member.')


class LitigationHoldInput(MailboxInput):
    enabled: Flag = Field(description='True places the mailbox on hold, false releases it.')
    duration_days: Optional[Whole] = Field(None, ge=1, le=36500, description='Days to hold items. Empty holds them until the hold is removed.')


class AuditLogInput(_Window):
    _max_days = 180
    _label = 'Unified audit log'
    users: Optional[Annotated[List[Email], BeforeValidator(_list), Field(min_length=1, max_length=50)]] = Field(
        None, description='Users to search for: a list, or email addresses separated by commas.')
    operations: Optional[Annotated[List[AuditOperation], BeforeValidator(_list), Field(max_length=50)]] = Field(
        None, description='Audit operation names such as MailItemsAccessed: a list, or names separated by commas.')
    result_size: Whole = Field(100, ge=1, le=5000, description=SIZE)


class GetBlockListInput(_In):
    list_type: Literal['Sender', 'Url', 'FileHash', 'IP'] = Field(description='Which list to read.')
    entry: Optional[Text] = Field(None, description='Only this exact value. Empty returns the whole list.')


class BlockSenderInput(_In):
    sender: Email = Field(description='Email address to block for the whole tenant.')
    expiration_days: Whole = Field(30, ge=1, le=365, description='Days until the block ends by itself.')


class SenderInput(_In):
    sender: Email = Field(description='Email address to remove from the tenant block list.')


class GetDomainsInput(_In):
    domain: Optional[Domain] = Field(None, description='One domain name. Empty returns all accepted domains.')


class GetConnectorsInput(_In):
    direction: Literal['both', 'inbound', 'outbound'] = Field('both', description='Which mail flow connectors to return.')


class PowerShellInput(BaseModel):
    model_config = ConfigDict(extra='ignore')
    powerShellCommand: str = Field(min_length=1, description="PowerShell text to run with the app's Exchange role. Never build it from alert fields.")


# --- outputs --------------------------------------------------------------------------------------------------------

class _Out(BaseModel):
    model_config = ConfigDict(extra='allow')


class Mailbox(_Out):
    DisplayName: Optional[str] = None
    PrimarySmtpAddress: Optional[str] = None
    RecipientTypeDetails: Optional[str] = None
    ExchangeGuid: Optional[str] = None
    ForwardingAddress: Optional[str] = None
    ForwardingSmtpAddress: Optional[str] = None
    DeliverToMailboxAndForward: Optional[bool] = None
    LitigationHoldEnabled: Optional[bool] = None
    AuditEnabled: Optional[bool] = None
    WhenCreated: Optional[str] = None


class MailboxStatistics(_Out):
    DisplayName: Optional[str] = None
    ItemCount: Optional[int] = None
    TotalItemSize: Optional[str] = None
    LastLogonTime: Optional[str] = None
    LastUserActionTime: Optional[str] = None


class FullAccessGrant(_Out):
    User: Optional[str] = None
    AccessRights: Optional[List[str]] = None


class SendAsGrant(_Out):
    Trustee: Optional[str] = None
    AccessRights: Optional[List[str]] = None


class MailboxPermissions(_Out):
    mailbox: Optional[str] = None
    fullAccess: Optional[List[FullAccessGrant]] = None
    sendAs: Optional[List[SendAsGrant]] = None
    sendOnBehalf: Optional[List[Any]] = None


class PermissionChange(_Out):
    changed: Optional[bool] = None
    permission: Optional[str] = None
    readBack: Optional[MailboxPermissions] = None


class MailboxForwarding(_Out):
    DisplayName: Optional[str] = None
    PrimarySmtpAddress: Optional[str] = None
    ForwardingAddress: Optional[str] = None
    ForwardingSmtpAddress: Optional[str] = None
    DeliverToMailboxAndForward: Optional[bool] = None


class InboxRule(_Out):
    Name: Optional[str] = None
    Identity: Optional[str] = None
    Enabled: Optional[bool] = None
    Priority: Optional[int] = None
    Description: Optional[str] = None
    ForwardTo: Optional[List[str]] = None
    ForwardAsAttachmentTo: Optional[List[str]] = None
    RedirectTo: Optional[List[str]] = None
    DeleteMessage: Optional[bool] = None
    MoveToFolder: Optional[str] = None
    MarkAsRead: Optional[bool] = None
    From: Optional[List[str]] = None
    SubjectContainsWords: Optional[List[str]] = None


class InboxRuleRemoval(_Out):
    removed: Optional[bool] = None
    reason: Optional[str] = None
    rulesMatchedBefore: Optional[int] = None
    rulesMatchedAfter: Optional[int] = None


class TransportRule(_Out):
    Name: Optional[str] = None
    Identity: Optional[str] = None
    State: Optional[str] = None
    Priority: Optional[int] = None
    Mode: Optional[str] = None
    Comments: Optional[str] = None
    WhenChanged: Optional[str] = None


class TracedMessage(_Out):
    Received: Optional[str] = None
    SenderAddress: Optional[str] = None
    RecipientAddress: Optional[str] = None
    Subject: Optional[str] = None
    Status: Optional[str] = None
    MessageId: Optional[str] = None
    MessageTraceId: Optional[str] = None
    FromIP: Optional[str] = None
    ToIP: Optional[str] = None
    Size: Optional[int] = None


class QuarantinedMessage(_Out):
    Identity: Optional[str] = None
    ReceivedTime: Optional[str] = None
    SenderAddress: Optional[str] = None
    RecipientAddress: Optional[List[str]] = None
    Subject: Optional[str] = None
    Type: Optional[str] = None
    Direction: Optional[str] = None
    PolicyType: Optional[str] = None
    ReleaseStatus: Optional[str] = None
    Expires: Optional[str] = None


class QuarantineDeletion(_Out):
    identity: Optional[str] = None
    matchedBefore: Optional[int] = None
    deleteRequested: Optional[bool] = None


class DistributionGroup(_Out):
    DisplayName: Optional[str] = None
    PrimarySmtpAddress: Optional[str] = None
    GroupType: Optional[str] = None
    ManagedBy: Optional[List[str]] = None
    Identity: Optional[str] = None
    MemberJoinRestriction: Optional[str] = None


class GroupMember(_Out):
    DisplayName: Optional[str] = None
    PrimarySmtpAddress: Optional[str] = None
    RecipientTypeDetails: Optional[str] = None


class MemberAdded(_Out):
    changed: Optional[bool] = None
    memberPresent: Optional[bool] = None
    readBack: Optional[List[GroupMember]] = None


class MemberRemoved(_Out):
    changed: Optional[bool] = None
    memberPresent: Optional[bool] = None


class LitigationHold(_Out):
    DisplayName: Optional[str] = None
    PrimarySmtpAddress: Optional[str] = None
    LitigationHoldEnabled: Optional[bool] = None
    LitigationHoldDuration: Optional[str] = None
    LitigationHoldDate: Optional[str] = None


class AuditRecord(_Out):
    CreationDate: Optional[str] = None
    UserIds: Optional[str] = None
    Operations: Optional[str] = None
    RecordType: Optional[str] = None
    Identity: Optional[str] = None
    AuditData: Optional[str] = None


class MailboxAuditStatus(_Out):
    DisplayName: Optional[str] = None
    PrimarySmtpAddress: Optional[str] = None
    AuditEnabled: Optional[bool] = None
    AuditLogAgeLimit: Optional[str] = None
    AuditAdmin: Optional[List[str]] = None
    AuditDelegate: Optional[List[str]] = None
    AuditOwner: Optional[List[str]] = None


class BlockEntry(_Out):
    Identity: Optional[str] = None
    Value: Optional[str] = None
    Action: Optional[str] = None
    ExpirationDate: Optional[str] = None


class BlockListEntry(BlockEntry):
    ListSubType: Optional[str] = None
    Notes: Optional[str] = None


class SenderBlocked(_Out):
    changed: Optional[bool] = None
    status: Optional[str] = None
    entries: Optional[List[BlockEntry]] = None


class SenderUnblocked(_Out):
    changed: Optional[bool] = None
    status: Optional[str] = None
    removedCount: Optional[int] = None
    remaining: Optional[int] = None


class AcceptedDomain(_Out):
    Name: Optional[str] = None
    DomainName: Optional[str] = None
    DomainType: Optional[str] = None
    Default: Optional[bool] = None


class MailConnector(_Out):
    Direction: Optional[str] = None
    Name: Optional[str] = None
    Enabled: Optional[bool] = None
    ConnectorType: Optional[str] = None
    SenderDomains: Optional[List[str]] = None
    SenderIPAddresses: Optional[List[str]] = None
    RestrictDomainsToIPAddresses: Optional[bool] = None
    RecipientDomains: Optional[List[str]] = None
    SmartHosts: Optional[List[str]] = None
    TlsSettings: Optional[Union[str, int]] = None


def _rows(item):
    """The output of an operation that returns a list: {"count": n, "items": [...]}."""
    return type(item.__name__ + 'List', (_Out,), {'__annotations__': {'count': int, 'items': List[item]}, '__module__': __name__})


class AnyRows(_Out):
    count: int
    items: List[Any]


OPERATION_MODELS = {
    'get_mailbox': (GetMailboxInput, _rows(Mailbox)),
    'get_mailbox_statistics': (MailboxInput, _rows(MailboxStatistics)),
    'get_mailbox_permissions': (MailboxInput, MailboxPermissions),
    'add_mailbox_permission': (MailboxPermissionInput, PermissionChange),
    'remove_mailbox_permission': (MailboxPermissionInput, PermissionChange),
    'get_mailbox_forwarding': (MailboxInput, _rows(MailboxForwarding)),
    'clear_mailbox_forwarding': (MailboxInput, MailboxForwarding),
    'get_inbox_rules': (GetInboxRulesInput, _rows(InboxRule)),
    'disable_inbox_rule': (InboxRuleInput, _rows(InboxRule)),
    'remove_inbox_rule': (InboxRuleInput, InboxRuleRemoval),
    'get_transport_rules': (GetTransportRulesInput, _rows(TransportRule)),
    'set_transport_rule_state': (SetTransportRuleInput, TransportRule),
    'get_message_trace': (MessageTraceInput, _rows(TracedMessage)),
    'get_quarantine_messages': (GetQuarantineInput, _rows(QuarantinedMessage)),
    'release_quarantine_message': (QuarantineMessageInput, QuarantinedMessage),
    'delete_quarantine_message': (QuarantineMessageInput, QuarantineDeletion),
    'get_distribution_groups': (GetGroupsInput, _rows(DistributionGroup)),
    'get_distribution_group_members': (GroupInput, _rows(GroupMember)),
    'add_distribution_group_member': (GroupMemberInput, MemberAdded),
    'remove_distribution_group_member': (GroupMemberInput, MemberRemoved),
    'set_litigation_hold': (LitigationHoldInput, LitigationHold),
    'search_unified_audit_log': (AuditLogInput, _rows(AuditRecord)),
    'get_mailbox_audit_status': (MailboxInput, MailboxAuditStatus),
    'get_tenant_block_list': (GetBlockListInput, _rows(BlockListEntry)),
    'block_sender': (BlockSenderInput, SenderBlocked),
    'unblock_sender': (SenderInput, SenderUnblocked),
    'get_accepted_domains': (GetDomainsInput, _rows(AcceptedDomain)),
    'get_connectors': (GetConnectorsInput, _rows(MailConnector)),
    'execute_powershell_command': (PowerShellInput, AnyRows),
}
