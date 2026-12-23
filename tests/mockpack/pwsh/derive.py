#!/usr/bin/env python3
"""Write the derived fixtures: cases the tenant could not show without a write (no mail flow rule, quarantined
message, connector, block-list entry, forwarding or distribution group exists in the recording tenant).

Each one reuses the recorded fixture of the same operation for its match block and swaps in a stdout built from
the cmdlet's documented property set, with provenance "derived" and placeholder values only. Run from this folder:
python3 derive.py
"""
import json
from pathlib import Path

CASES = Path(__file__).resolve().parent / 'cases'
BOX = None


def load(name):
    return json.loads((CASES / f'{name}.json').read_text())


def mailbox():
    return load('get_mailbox--ok-normal')['match']['params']['identity']


def derive(base, case, rows, params=None):
    src = load(base)
    out = {
        'operation': src['operation'], 'case': case, 'provenance': 'derived', 'module': src['module'],
        'match': dict(src['match'], params=dict(src['match']['params'], **(params or {}))),
        'response': {'stdout': 'EXO_RESULT:' + json.dumps(rows, separators=(',', ':')) + '\n', 'stderr': '', 'exit_code': 0},
    }
    (CASES / f"{out['operation']}--{case}.json").write_text(json.dumps(out, indent=2, sort_keys=True) + '\n')


def main():
    box = mailbox()
    derive('get_mailbox_forwarding--ok-normal', 'ok-forwarding', [{
        'DisplayName': 'Person A', 'PrimarySmtpAddress': box, 'ForwardingAddress': None,
        'ForwardingSmtpAddress': 'smtp:drop@mail-sink.example.net', 'DeliverToMailboxAndForward': False}],
        params={'identity': 'forwarding.' + box})
    derive('get_mailbox_permissions--ok-normal', 'ok-delegated', [{
        'mailbox': box,
        'fullAccess': [{'User': 'user-aa000001@example.com', 'AccessRights': ['FullAccess']}],
        'sendAs': [{'Trustee': 'user-aa000001@example.com', 'AccessRights': ['SendAs']}],
        'sendOnBehalf': []}], params={'identity': 'delegated.' + box})
    derive('get_inbox_rules--ok-empty', 'ok-forwarding', [{
        'Name': 'fwd-all', 'Identity': '00000000-0000-5000-8000-000000000001\\1', 'Enabled': True, 'Priority': 1,
        'Description': 'If the message: Apply to all messages. Do the following: forward the message to drop@mail-sink.example.net.',
        'ForwardTo': ['"drop@mail-sink.example.net" [SMTP:drop@mail-sink.example.net]'], 'ForwardAsAttachmentTo': None,
        'RedirectTo': None, 'DeleteMessage': False, 'MoveToFolder': None, 'MarkAsRead': False, 'From': None,
        'SubjectContainsWords': None}], params={'identity': 'forwarding.' + box})
    derive('get_transport_rules--ok-empty', 'ok-normal', [{
        'Name': 'Block external forwarding', 'Identity': 'Block external forwarding', 'State': 'Enabled', 'Priority': 0,
        'Mode': 'Enforce', 'Comments': 'Reject auto-forwarded mail to external recipients',
        'WhenChanged': '1970-01-01T00:00:00Z'}], params={'rule': None})
    derive('get_quarantine_messages--ok-empty', 'ok-normal', [{
        'Identity': '00000000-0000-5000-8000-000000000002\\00000000-0000-5000-8000-000000000003',
        'ReceivedTime': '1970-01-01T00:00:00Z', 'SenderAddress': 'user-bb000001@example.net', 'RecipientAddress': [box],
        'Subject': 'Invoice overdue', 'Type': 'Phish', 'Direction': 'Inbound', 'PolicyType': 'AntiPhishPolicy',
        'ReleaseStatus': 'NOTRELEASED', 'Expires': '1970-01-31T00:00:00Z'}])
    derive('get_connectors--ok-empty', 'ok-normal', [
        {'Direction': 'inbound', 'Name': 'Partner mail gateway', 'Enabled': True, 'ConnectorType': 'Partner',
         'SenderDomains': ['smtp:*.partner.example.net;1'], 'SenderIPAddresses': [], 'RestrictDomainsToIPAddresses': False,
         'TlsSettings': 'EncryptionOnly'},
        {'Direction': 'outbound', 'Name': 'Smart host relay', 'Enabled': True, 'ConnectorType': 'Partner',
         'RecipientDomains': ['partner.example.net'], 'SmartHosts': ['relay.partner.example.net'], 'TlsSettings': 'CertificateValidation'}])
    derive('get_tenant_block_list--ok-empty', 'ok-normal', [{
        'Identity': 'RgAAAAAA', 'Value': 'user-cc000001@example.net', 'Action': 'Block', 'ListSubType': 'Tenant',
        'ExpirationDate': '1970-01-31T00:00:00Z', 'Notes': 'phish sender'}])
    derive('get_distribution_groups--ok-empty', 'ok-normal', [{
        'DisplayName': 'SOC Alerts', 'PrimarySmtpAddress': 'soc-alerts@contoso.example', 'GroupType': 'Universal, SecurityEnabled'.replace(', SecurityEnabled', ''),
        'ManagedBy': ['Admin User'], 'Identity': 'SOC Alerts', 'MemberJoinRestriction': 'Closed'}])


if __name__ == '__main__':
    main()
