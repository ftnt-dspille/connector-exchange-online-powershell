"""Typed Exchange Online operations.

Each operation validates its inputs, then runs one fixed PowerShell body through runner.run_script.
Inputs travel as data (EXO_PARAMS), never as script text. Write operations read the object back
after the change and return it as readBack, so a playbook can show the state that results.
"""
from collections import namedtuple

from pydantic import ValidationError

from connectors.core.connector import ConnectorError
from .runner import run_script
from .typed import OPERATION_MODELS

Op = namedtuple('Op', 'name title description mode body single readback_note')


def validate(name, params):
    """The validated input model of an operation, or a ConnectorError that names the field."""
    if params is not None and not isinstance(params, dict):
        raise ConnectorError('Parameters must be an object')
    model = OPERATION_MODELS[name][0]
    try:
        return model.model_validate(params or {})
    except ValidationError as error:
        first = error.errors()[0]
    names = {(info.alias or key): key for key, info in model.model_fields.items()}
    field = names.get(first['loc'][0], first['loc'][0]) if first['loc'] else ''
    if first['type'] == 'extra_forbidden':
        raise ConnectorError('Unknown parameter for {}: {}'.format(name, field))
    if first['type'] == 'missing':
        raise ConnectorError('{} is required'.format(field))
    message = str(first['ctx']['error']) if 'error' in first.get('ctx', {}) else first['msg'][:1].lower() + first['msg'][1:]
    raise ConnectorError('{} {}'.format(field, message.replace('input should be', 'must be')).strip())


# ---------------------------------------------------------------------------
# PowerShell bodies. Each reads $p (the validated payload) and writes objects to the pipeline.
# Field lists are fixed here, so output stays small and predictable.
# ---------------------------------------------------------------------------

# Get-EXOMailbox returns only a small default property set; every other field comes back null unless it is named
# in -Properties. Without this a mailbox that forwards mail would read as not forwarding.
EXO_PROPS = ('ExchangeGuid, ForwardingAddress, ForwardingSmtpAddress, DeliverToMailboxAndForward, LitigationHoldEnabled, '
             'LitigationHoldDuration, LitigationHoldDate, AuditEnabled, AuditLogAgeLimit, AuditAdmin, AuditDelegate, '
             'AuditOwner, WhenCreated')

MAILBOX_FIELDS = ('DisplayName, PrimarySmtpAddress, RecipientTypeDetails, ExchangeGuid, ForwardingAddress, '
                  'ForwardingSmtpAddress, DeliverToMailboxAndForward, LitigationHoldEnabled, AuditEnabled, WhenCreated')

BODY_GET_MAILBOX = '''
if ($p.identity) { Get-EXOMailbox -Identity $p.identity -Properties %s -ErrorAction Stop | Select-Object %s }
else { Get-EXOMailbox -ResultSize $p.resultSize -Properties %s | Select-Object %s }
''' % (EXO_PROPS, MAILBOX_FIELDS, EXO_PROPS, MAILBOX_FIELDS)

BODY_GET_MAILBOX_STATS = '''
Get-EXOMailboxStatistics -Identity $p.identity | Select-Object DisplayName, ItemCount, @{ n = 'TotalItemSize'; e = { [string]$_.TotalItemSize } }, LastLogonTime, LastUserActionTime
'''

BODY_GET_PERMS = '''
Get-MbxPerms $p.identity
'''

BODY_ADD_PERM = '''
switch ($p.permission) {
    'FullAccess' { Add-MailboxPermission -Identity $p.identity -User $p.trustee -AccessRights FullAccess -AutoMapping:$false -Confirm:$false | Out-Null }
    'SendAs'     { Add-RecipientPermission -Identity $p.identity -Trustee $p.trustee -AccessRights SendAs -Confirm:$false | Out-Null }
    'SendOnBehalf' { Set-Mailbox -Identity $p.identity -GrantSendOnBehalfTo @{ Add = $p.trustee } | Out-Null }
}
[pscustomobject]@{ changed = $true; permission = $p.permission; readBack = (Get-MbxPerms $p.identity) }
'''

BODY_REMOVE_PERM = '''
switch ($p.permission) {
    'FullAccess' { Remove-MailboxPermission -Identity $p.identity -User $p.trustee -AccessRights FullAccess -Confirm:$false | Out-Null }
    'SendAs'     { Remove-RecipientPermission -Identity $p.identity -Trustee $p.trustee -AccessRights SendAs -Confirm:$false | Out-Null }
    'SendOnBehalf' { Set-Mailbox -Identity $p.identity -GrantSendOnBehalfTo @{ Remove = $p.trustee } | Out-Null }
}
[pscustomobject]@{ changed = $true; permission = $p.permission; readBack = (Get-MbxPerms $p.identity) }
'''

FORWARD_FIELDS = 'ForwardingAddress, ForwardingSmtpAddress, DeliverToMailboxAndForward'

BODY_GET_FORWARD = '''
Get-EXOMailbox -Identity $p.identity -Properties %s -ErrorAction Stop | Select-Object DisplayName, PrimarySmtpAddress, %s
''' % (FORWARD_FIELDS, FORWARD_FIELDS)

BODY_CLEAR_FORWARD = '''
Set-Mailbox -Identity $p.identity -ForwardingAddress $null -ForwardingSmtpAddress $null -DeliverToMailboxAndForward $false
Get-EXOMailbox -Identity $p.identity -Properties %s | Select-Object DisplayName, PrimarySmtpAddress, %s
''' % (FORWARD_FIELDS, FORWARD_FIELDS)

RULE_FIELDS = 'Name, Identity, Enabled, Priority, Description, ForwardTo, ForwardAsAttachmentTo, RedirectTo, DeleteMessage, MoveToFolder, MarkAsRead, From, SubjectContainsWords'

BODY_GET_INBOX_RULES = '''
Get-InboxRule -Mailbox $p.identity -IncludeHidden:$p.includeHidden | Select-Object %s
''' % RULE_FIELDS

BODY_DISABLE_INBOX_RULE = '''
Disable-InboxRule -Identity $p.rule -Mailbox $p.identity -Confirm:$false | Out-Null
Get-InboxRule -Mailbox $p.identity -IncludeHidden | Where-Object { $_.Name -eq $p.rule -or $_.Identity -eq $p.rule } | Select-Object %s
''' % RULE_FIELDS

BODY_REMOVE_INBOX_RULE = '''
$before = @(Get-InboxRule -Mailbox $p.identity -IncludeHidden | Where-Object { $_.Name -eq $p.rule -or $_.Identity -eq $p.rule })
if ($before.Count -eq 0) { [pscustomobject]@{ removed = $false; reason = 'no inbox rule with that name or identity' } }
else {
    Remove-InboxRule -Identity $p.rule -Mailbox $p.identity -Confirm:$false | Out-Null
    $still = @(Get-InboxRule -Mailbox $p.identity -IncludeHidden | Where-Object { $_.Name -eq $p.rule -or $_.Identity -eq $p.rule })
    [pscustomobject]@{ removed = ($still.Count -eq 0); rulesMatchedBefore = $before.Count; rulesMatchedAfter = $still.Count }
}
'''

TRANSPORT_FIELDS = 'Name, Identity, State, Priority, Mode, Comments, WhenChanged'

BODY_GET_TRANSPORT = '''
if ($p.rule) { Get-TransportRule -Identity $p.rule -ErrorAction Stop | Select-Object %s }
else { Get-TransportRule | Select-Object %s }
''' % (TRANSPORT_FIELDS, TRANSPORT_FIELDS)

BODY_SET_TRANSPORT = '''
if ($p.enabled) { Enable-TransportRule -Identity $p.rule -Confirm:$false | Out-Null }
else { Disable-TransportRule -Identity $p.rule -Confirm:$false | Out-Null }
Get-TransportRule -Identity $p.rule | Select-Object %s
''' % TRANSPORT_FIELDS

BODY_MESSAGE_TRACE = '''
$args2 = @{ StartDate = (ToUtc $p.startDate); EndDate = (ToUtc $p.endDate); ResultSize = $p.resultSize }
if ($p.sender) { $args2.SenderAddress = $p.sender }
if ($p.recipient) { $args2.RecipientAddress = $p.recipient }
if ($p.messageId) { $args2.MessageId = $p.messageId }
Get-MessageTraceV2 @args2 | Select-Object Received, SenderAddress, RecipientAddress, Subject, Status, MessageId, MessageTraceId, FromIP, ToIP, Size
'''

QUARANTINE_FIELDS = 'Identity, ReceivedTime, SenderAddress, RecipientAddress, Subject, Type, Direction, PolicyType, ReleaseStatus, Expires'

BODY_GET_QUARANTINE = '''
$args2 = @{ StartReceivedDate = (ToUtc $p.startDate); EndReceivedDate = (ToUtc $p.endDate); PageSize = $p.resultSize }
if ($p.sender) { $args2.SenderAddress = $p.sender }
if ($p.recipient) { $args2.RecipientAddress = $p.recipient }
Get-QuarantineMessage @args2 | Select-Object %s
''' % QUARANTINE_FIELDS

BODY_RELEASE_QUARANTINE = '''
Release-QuarantineMessage -Identity $p.identity -ReleaseToAll -Confirm:$false | Out-Null
Get-QuarantineMessage -Identity $p.identity | Select-Object %s
''' % QUARANTINE_FIELDS

BODY_DELETE_QUARANTINE = '''
$before = @(Get-QuarantineMessage -Identity $p.identity -ErrorAction SilentlyContinue)
Delete-QuarantineMessage -Identity $p.identity -Confirm:$false | Out-Null
[pscustomobject]@{ identity = $p.identity; matchedBefore = $before.Count; deleteRequested = $true }
'''

GROUP_FIELDS = 'DisplayName, PrimarySmtpAddress, GroupType, ManagedBy, Identity, MemberJoinRestriction'
MEMBER_FIELDS = 'DisplayName, PrimarySmtpAddress, RecipientTypeDetails'

BODY_GET_GROUP = '''
if ($p.group) { Get-DistributionGroup -Identity $p.group -ErrorAction Stop | Select-Object %s }
else { Get-DistributionGroup -ResultSize $p.resultSize | Select-Object %s }
''' % (GROUP_FIELDS, GROUP_FIELDS)

BODY_GET_MEMBERS = '''
Get-DistributionGroupMember -Identity $p.group -ResultSize Unlimited -ErrorAction Stop | Select-Object %s
''' % MEMBER_FIELDS

BODY_ADD_MEMBER = '''
Add-DistributionGroupMember -Identity $p.group -Member $p.member -Confirm:$false | Out-Null
$found = @(Get-DistributionGroupMember -Identity $p.group -ResultSize Unlimited | Where-Object { $_.PrimarySmtpAddress -eq $p.member -or $_.Identity -eq $p.member })
[pscustomobject]@{ changed = $true; memberPresent = ($found.Count -gt 0); readBack = @($found | Select-Object %s) }
''' % MEMBER_FIELDS

BODY_REMOVE_MEMBER = '''
Remove-DistributionGroupMember -Identity $p.group -Member $p.member -Confirm:$false | Out-Null
$found = @(Get-DistributionGroupMember -Identity $p.group -ResultSize Unlimited | Where-Object { $_.PrimarySmtpAddress -eq $p.member -or $_.Identity -eq $p.member })
[pscustomobject]@{ changed = $true; memberPresent = ($found.Count -gt 0) }
'''

BODY_SET_LITIGATION_HOLD = '''
if ($p.enabled -and $p.durationDays) { Set-Mailbox -Identity $p.identity -LitigationHoldEnabled $true -LitigationHoldDuration $p.durationDays -Confirm:$false | Out-Null }
else { Set-Mailbox -Identity $p.identity -LitigationHoldEnabled $p.enabled -Confirm:$false | Out-Null }
Get-EXOMailbox -Identity $p.identity -Properties LitigationHoldEnabled, LitigationHoldDuration, LitigationHoldDate | Select-Object DisplayName, PrimarySmtpAddress, LitigationHoldEnabled, LitigationHoldDuration, LitigationHoldDate
'''

BODY_AUDIT_LOG = '''
$args2 = @{ StartDate = (ToUtc $p.startDate); EndDate = (ToUtc $p.endDate); ResultSize = $p.resultSize }
if ($p.users) { $args2.UserIds = [string[]]$p.users }
if ($p.operations) { $args2.Operations = [string[]]$p.operations }
Search-UnifiedAuditLog @args2 | Select-Object CreationDate, UserIds, Operations, RecordType, Identity, AuditData
'''

BODY_MAILBOX_AUDIT = '''
Get-EXOMailbox -Identity $p.identity -Properties AuditEnabled, AuditLogAgeLimit, AuditAdmin, AuditDelegate, AuditOwner -ErrorAction Stop | Select-Object DisplayName, PrimarySmtpAddress, AuditEnabled, AuditLogAgeLimit, AuditAdmin, AuditDelegate, AuditOwner
'''

BODY_GET_BLOCK = '''
Get-TenantAllowBlockListItems -ListType $p.listType | Where-Object { -not $p.entry -or $_.Value -eq $p.entry } | Select-Object Identity, Value, Action, ListSubType, ExpirationDate, Notes
'''

BODY_BLOCK_SENDER = '''
$existing = @(Get-TenantAllowBlockListItems -ListType Sender | Where-Object { $_.Value -eq $p.sender })
if ($existing.Count -gt 0) {
    [pscustomobject]@{ changed = $false; status = 'already_listed'; entries = @($existing | Select-Object Identity, Value, Action, ExpirationDate) }
}
else {
    New-TenantAllowBlockListItems -ListType Sender -Block -Entries $p.sender -ExpirationDate ((Get-Date).ToUniversalTime().AddDays($p.expirationDays)) | Out-Null
    $after = @(Get-TenantAllowBlockListItems -ListType Sender | Where-Object { $_.Value -eq $p.sender })
    [pscustomobject]@{ changed = ($after.Count -gt 0); status = 'blocked'; entries = @($after | Select-Object Identity, Value, Action, ExpirationDate) }
}
'''

BODY_UNBLOCK_SENDER = '''
$existing = @(Get-TenantAllowBlockListItems -ListType Sender | Where-Object { $_.Value -eq $p.sender })
if ($existing.Count -eq 0) { [pscustomobject]@{ changed = $false; status = 'not_listed' } }
else {
    Remove-TenantAllowBlockListItems -ListType Sender -Ids @($existing | ForEach-Object { $_.Identity }) | Out-Null
    $after = @(Get-TenantAllowBlockListItems -ListType Sender | Where-Object { $_.Value -eq $p.sender })
    [pscustomobject]@{ changed = ($after.Count -eq 0); status = 'unblocked'; removedCount = $existing.Count; remaining = $after.Count }
}
'''

BODY_GET_DOMAINS = '''
if ($p.domain) { Get-AcceptedDomain -Identity $p.domain -ErrorAction Stop | Select-Object Name, DomainName, DomainType, Default }
else { Get-AcceptedDomain | Select-Object Name, DomainName, DomainType, Default }
'''

BODY_GET_CONNECTORS = '''
$out = @()
if ($p.direction -ne 'outbound') { $out += @(Get-InboundConnector | Select-Object @{n='Direction';e={'inbound'}}, Name, Enabled, ConnectorType, SenderDomains, SenderIPAddresses, RestrictDomainsToIPAddresses, TlsSettings) }
if ($p.direction -ne 'inbound') { $out += @(Get-OutboundConnector | Select-Object @{n='Direction';e={'outbound'}}, Name, Enabled, ConnectorType, RecipientDomains, SmartHosts, TlsSettings) }
$out
'''

BODY_FREE_FORM = '''
& ([scriptblock]::Create($env:EXO_COMMAND))
'''

BODY_HEALTH = '''
Get-AcceptedDomain | Select-Object -First 1 Name
'''


def _run(op, config, params):
    payload = validate(op.name, params).model_dump(by_alias=True)
    result = run_script(config, op.body, payload)
    if op.single:
        return result[0] if result else {}
    return {'count': len(result), 'items': result}


def _free_form(config, params):
    command = validate('execute_powershell_command', params).powerShellCommand
    if not command.strip():
        raise ConnectorError('powerShellCommand is required')
    result = run_script(config, BODY_FREE_FORM, None, command=command)
    return {'count': len(result), 'items': result}


OPS = [
    Op('get_mailbox', 'Get mailbox', 'Read one mailbox by identity, or list mailboxes (up to result_size).', 'read',
       BODY_GET_MAILBOX, False, 'none'),
    Op('get_mailbox_statistics', 'Get mailbox statistics', 'Item count, size and last logon for one mailbox.', 'read',
       BODY_GET_MAILBOX_STATS, False, 'none'),
    Op('get_mailbox_permissions', 'Get mailbox permissions', 'Full Access, Send As and Send on Behalf grants on one mailbox.', 'read',
       BODY_GET_PERMS, True, 'none'),
    Op('add_mailbox_permission', 'Add mailbox permission', 'Grant Full Access, Send As or Send on Behalf to a trustee, then read the grants back.', 'write',
       BODY_ADD_PERM, True, 'readBack = permission grants after the change'),
    Op('remove_mailbox_permission', 'Remove mailbox permission', 'Remove a Full Access, Send As or Send on Behalf grant, then read the grants back.', 'write',
       BODY_REMOVE_PERM, True, 'readBack = permission grants after the change'),
    Op('get_mailbox_forwarding', 'Get mailbox forwarding', 'Forwarding address, SMTP forwarding address and keep-a-copy setting.', 'read',
       BODY_GET_FORWARD, False, 'none'),
    Op('clear_mailbox_forwarding', 'Clear mailbox forwarding', 'Remove the forwarding address and SMTP forwarding on a mailbox, then read it back.', 'write',
       BODY_CLEAR_FORWARD, True, 'readBack = forwarding fields after the change'),
    Op('get_inbox_rules', 'Get inbox rules', 'Inbox rules on a mailbox, with forwarding, redirect and delete actions.', 'read',
       BODY_GET_INBOX_RULES, False, 'none'),
    Op('disable_inbox_rule', 'Disable inbox rule', 'Disable one inbox rule (name or identity) and read it back.', 'write',
       BODY_DISABLE_INBOX_RULE, False, 'readBack = the rule after the change'),
    Op('remove_inbox_rule', 'Remove inbox rule', 'Delete one inbox rule (name or identity) and confirm it is gone.', 'destructive',
       BODY_REMOVE_INBOX_RULE, True, 'removed and match counts before and after'),
    Op('get_transport_rules', 'Get mail flow rules', 'Mail flow (transport) rules, or one rule by name.', 'read',
       BODY_GET_TRANSPORT, False, 'none'),
    Op('set_transport_rule_state', 'Enable or disable mail flow rule', 'Enable (enabled = true) or disable (enabled = false) one mail flow rule, then read it back.', 'write',
       BODY_SET_TRANSPORT, True, 'readBack = the rule after the change'),
    Op('get_message_trace', 'Get message trace', 'Message trace by sender, recipient or message id (up to 10 days).', 'read',
       BODY_MESSAGE_TRACE, False, 'none'),
    Op('get_quarantine_messages', 'Get quarantined messages', 'Quarantined messages by sender or recipient in a received-date window (up to 30 days).', 'read',
       BODY_GET_QUARANTINE, False, 'none'),
    Op('release_quarantine_message', 'Release quarantined message', 'Release one quarantined message to all its recipients, then read its status back.', 'write',
       BODY_RELEASE_QUARANTINE, True, 'readBack = the message after release'),
    Op('delete_quarantine_message', 'Delete quarantined message', 'Delete one quarantined message.', 'destructive',
       BODY_DELETE_QUARANTINE, True, 'matchedBefore = 1 when it was found'),
    Op('get_distribution_groups', 'Get distribution groups', 'One distribution group by name or address, or a list.', 'read',
       BODY_GET_GROUP, False, 'none'),
    Op('get_distribution_group_members', 'Get distribution group members', 'Members of one distribution group.', 'read',
       BODY_GET_MEMBERS, False, 'none'),
    Op('add_distribution_group_member', 'Add distribution group member', 'Add a member to a distribution group and confirm it is listed.', 'write',
       BODY_ADD_MEMBER, True, 'memberPresent after the change'),
    Op('remove_distribution_group_member', 'Remove distribution group member', 'Remove a member from a distribution group and confirm it is gone.', 'write',
       BODY_REMOVE_MEMBER, True, 'memberPresent after the change'),
    Op('set_litigation_hold', 'Set litigation hold', 'Turn litigation hold on (with an optional duration in days) or off, then read it back.', 'write',
       BODY_SET_LITIGATION_HOLD, True, 'readBack = hold state after the change'),
    Op('search_unified_audit_log', 'Search unified audit log', 'Unified audit log for a window (up to 180 days), optionally by user and operation.', 'read',
       BODY_AUDIT_LOG, False, 'none'),
    Op('get_mailbox_audit_status', 'Get mailbox auditing status', 'Mailbox audit flags (owner, delegate, admin) and audit log age limit.', 'read',
       BODY_MAILBOX_AUDIT, True, 'none'),
    Op('get_tenant_block_list', 'Get tenant allow/block list', 'Tenant allow/block list entries for one list type, optionally one value.', 'read',
       BODY_GET_BLOCK, False, 'none'),
    Op('block_sender', 'Block sender', 'Add a sender to the tenant block list for N days (default 30). Reports already_listed instead of duplicating.', 'write',
       BODY_BLOCK_SENDER, True, 'status and entries after the change'),
    Op('unblock_sender', 'Unblock sender', 'Remove a sender from the tenant block list. Reports not_listed when it is absent.', 'destructive',
       BODY_UNBLOCK_SENDER, True, 'status, removedCount and remaining'),
    Op('get_accepted_domains', 'Get accepted domains', 'Accepted domains in the organization, or one domain.', 'read',
       BODY_GET_DOMAINS, False, 'none'),
    Op('get_connectors', 'Get mail flow connectors', 'Inbound and outbound connectors (both by default).', 'read',
       BODY_GET_CONNECTORS, False, 'none'),
]

OPS_BY_NAME = {op.name: op for op in OPS}


def _make(op):
    def handler(config, params):
        return _run(op, config, params)
    handler.__name__ = op.name
    return handler


supported_operations = {op.name: _make(op) for op in OPS}
supported_operations['execute_powershell_command'] = _free_form


def health_check(config):
    """Runs one read that needs the same role as the operations, so a passing check means sign-in works."""
    result = run_script(config, BODY_HEALTH, None)
    return bool(result)
