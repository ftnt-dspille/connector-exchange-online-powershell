"""Run the connector's real operations against the fake pwsh, offline.

No tenant, no ExchangeOnlineManagement module and no network are used: the connector's runner starts the
`bin/pwsh` shim (pwshPath) and gets recorded output. Run: python3 -m pytest tests/mockpack/pwsh -q
"""
import importlib
import json
import os
import sys
import types
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
record = importlib.import_module('record')  # reuses the connector loader and the connectors.core stub
OPS, RUNNER = record.load_package()
FAKE = HERE / 'bin' / 'pwsh'
BOX = json.loads((HERE / 'cases' / 'get_mailbox--ok-normal.json').read_text())['match']['params']['identity']


@pytest.fixture()
def config(tmp_path, monkeypatch):
    cert = tmp_path / 'exo-cert.pem'
    cert.write_text('not a real certificate: the fake pwsh never reads it\n')
    monkeypatch.delenv('FAKE_PWSH_CASE', raising=False)
    return {'appID': '00000000-0000-5000-8000-000000000010', 'certificatePath': str(cert),
            'organization': 'contoso.example', 'pwshPath': str(FAKE), 'timeoutSeconds': '60'}


def run(config, op, params=None):
    return OPS.supported_operations[op](config, params or {})


def test_read_operations_return_recorded_data(config):
    mailbox = run(config, 'get_mailbox', {'identity': BOX})['items'][0]
    assert mailbox['PrimarySmtpAddress'] == BOX and mailbox['AuditEnabled'] is True
    listing = run(config, 'get_mailbox', {'result_size': 5})
    assert listing['count'] == 5
    assert run(config, 'get_mailbox_statistics', {'identity': BOX})['items'][0]['ItemCount'] > 0
    assert run(config, 'get_mailbox_permissions', {'identity': BOX})['fullAccess'] == []
    assert run(config, 'get_mailbox_forwarding', {'identity': BOX})['items'][0]['ForwardingSmtpAddress'] is None
    assert run(config, 'get_mailbox_audit_status', {'identity': BOX})['AuditLogAgeLimit'] == '90.00:00:00'
    assert run(config, 'get_inbox_rules', {'identity': BOX})['count'] == 0
    assert run(config, 'get_accepted_domains')['items'][0]['DomainType'] == 'Authoritative'
    assert run(config, 'get_message_trace', {'recipient': BOX})['count'] > 0


def test_derived_cases_serve_what_the_tenant_could_not_show(config):
    assert run(config, 'get_transport_rules')['items'][0]['State'] == 'Enabled'
    assert run(config, 'get_connectors')['count'] == 2
    assert run(config, 'get_mailbox_forwarding', {'identity': 'forwarding.' + BOX})['items'][0]['ForwardingSmtpAddress'].startswith('smtp:')


def test_empty_cases_on_request(config, monkeypatch):
    monkeypatch.setenv('FAKE_PWSH_CASE', 'ok-empty')
    assert run(config, 'get_transport_rules') == {'count': 0, 'items': []}


def test_free_form_command(config):
    out = run(config, 'execute_powershell_command',
              {'powerShellCommand': 'Get-AcceptedDomain | Select-Object Name, DomainName, DomainType'})
    assert out['count'] == 1


def test_health_check(config):
    assert OPS.health_check(config) is True


def test_not_found_errors_pass_through(config):
    with pytest.raises(Exception) as err:
        run(config, 'get_mailbox', {'identity': 'no.such.mailbox.example'})
    assert "couldn't be found" in str(err.value)
    with pytest.raises(Exception) as err:
        run(config, 'get_transport_rules', {'rule': 'No such mail flow rule'})
    assert "couldn't be found" in str(err.value)


@pytest.mark.parametrize('case, text', [
    ('err-bad-certificate', 'AADSTS700027'),
    ('err-bad-app-id', 'AADSTS700016'),
    ('err-bad-organization', 'AADSTS90002'),
])
def test_sign_in_errors(config, monkeypatch, case, text):
    monkeypatch.setenv('FAKE_PWSH_CASE', case)
    with pytest.raises(Exception) as err:
        run(config, 'get_accepted_domains')
    assert text in str(err.value)


def test_missing_role_errors(config, monkeypatch):
    monkeypatch.setenv('FAKE_PWSH_CASE', 'err-missing-role')
    with pytest.raises(Exception) as err:
        run(config, 'search_unified_audit_log', {'result_size': 5})
    assert 'is not recognized as a name of a cmdlet' in str(err.value)
    with pytest.raises(Exception) as err:
        run(config, 'execute_powershell_command', {'powerShellCommand': "Set-Mailbox -Identity '%s' -DeliverToMailboxAndForward $false -WhatIf" % BOX})
    assert 'Set-Mailbox' in str(err.value)


def test_unmatched_call_fails_loudly(config):
    with pytest.raises(Exception) as err:
        run(config, 'get_mailbox_statistics', {'identity': 'someone.else@contoso.example'})
    assert 'no fixture matches' in str(err.value)
