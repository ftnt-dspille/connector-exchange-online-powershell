"""The real connector against every recorded Exchange answer, with PowerShell replaced. No tenant needed."""
import importlib
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PWSH = ROOT / 'tests' / 'mockpack' / 'pwsh'
sys.path.insert(0, str(PWSH))
OPS, RUNNER = importlib.import_module('record').load_package()
MODELS = importlib.import_module('exo_pkg.typed').OPERATION_MODELS
CONNECTOR = importlib.import_module('exo_pkg.connector')
ConnectorError = OPS.ConnectorError
INFO = json.loads((ROOT / 'exchange-online-powershell' / 'info.json').read_text(encoding='utf-8'))
CASES = [json.loads(p.read_text(encoding='utf-8')) for p in sorted((PWSH / 'cases').glob('*.json'))]
FREE_FORM = 'execute_powershell_command'


@pytest.fixture
def config(tmp_path):
    cert = tmp_path / 'cert.pem'
    cert.write_text('the fake pwsh never reads this\n')
    return {'appID': '00000000-0000-5000-8000-000000000010', 'certificatePath': str(cert),
            'organization': 'contoso.example', 'pwshPath': str(PWSH / 'bin' / 'pwsh'), 'timeoutSeconds': '60'}


def call(config, operation, params=None):
    return CONNECTOR.Exchange_online_powershell().execute(config, operation, params or {})


def inputs_of(case):
    """The parameters a playbook would send to get this recorded answer."""
    if case['operation'] == FREE_FORM:
        return {'powerShellCommand': case['match']['command']}
    names = {(f.alias or n): n for n, f in MODELS[case['operation']][0].model_fields.items()}
    params = {names[k]: v for k, v in case['match']['params'].items()}
    if case['operation'] == 'get_message_trace' and not {'sender', 'recipient', 'message_id'} & set(params):
        params['recipient'] = 'someone@contoso.example'
    return params


def unknown_fields(value, path=''):
    """Fields the output models do not declare, anywhere in the answer."""
    if isinstance(value, list):
        return [f for item in value for f in unknown_fields(item, path)]
    if not hasattr(value, 'model_fields_set'):
        return []
    found = [path + name for name in value.model_extra or {}]
    return found + [f for name in type(value).model_fields
                    for f in unknown_fields(getattr(value, name), path + name + '.')]


def replay(case):
    """Answer with exactly this case, after checking the connector sent the script and inputs it was recorded with."""
    def run(argv, env, **_kwargs):
        match, sent = case['match'], json.loads(env['EXO_PARAMS'])
        assert (match.get('script_contains') or '') in argv[-1]
        assert {k: sent.get(k) for k in match['params']} == match['params']
        assert (match.get('command') or '') == env['EXO_COMMAND']
        r = case['response']
        return subprocess.CompletedProcess(argv, r['exit_code'], r['stdout'], r['stderr'])
    return run


@pytest.mark.parametrize('case', CASES, ids=lambda c: '{operation}--{case}'.format(**c))
def test_recorded_answer(case, config, monkeypatch):
    monkeypatch.setattr(RUNNER.subprocess, 'run', replay(case))
    if case['operation'] == 'health_check':
        assert CONNECTOR.Exchange_online_powershell().check_health(config) is True
    elif case['response']['exit_code']:
        with pytest.raises(ConnectorError) as error:
            call(config, case['operation'], inputs_of(case))
        assert '\x1b' not in str(error.value) and len(str(error.value)) > 20
    else:
        out = call(config, case['operation'], inputs_of(case))
        assert unknown_fields(MODELS[case['operation']][1].model_validate(out)) == []


def test_every_operation_has_a_model_a_recording_and_a_matching_info_entry():
    names = {o['operation'] for o in INFO['operations']}
    assert names == set(MODELS) == set(OPS.supported_operations)
    assert names <= {c['operation'] for c in CASES if not c['response']['exit_code']}
    for operation in INFO['operations']:
        fields = MODELS[operation['operation']][0].model_fields
        assert {p['name'] for p in operation['parameters']} == set(fields), operation['operation']
        for p in operation['parameters']:
            assert bool(p['required']) == fields[p['name']].is_required(), (operation['operation'], p['name'])
            if not p['required'] and p['value'] not in (None, ''):
                assert p['value'] == fields[p['name']].default, (operation['operation'], p['name'])


def test_info_json_matches_the_models():
    done = subprocess.run([sys.executable, str(ROOT / 'tools' / 'sync_info.py'), '--check'],
                          capture_output=True, text=True)
    assert done.returncode == 0, done.stderr


TRACE = {'sender': 'a@b.example'}


@pytest.mark.parametrize('operation, params, message', [
    ('get_mailbox_statistics', {}, 'identity is required'),
    ('get_mailbox_statistics', {'identity': ''}, 'identity is required'),
    ('get_mailbox_statistics', {'identity': "a'; Remove-Mailbox x"}, 'identity must be an email address, an alias or a GUID'),
    ('get_mailbox', {'nope': 1}, 'Unknown parameter for get_mailbox: nope'),
    ('get_mailbox', {'result_size': 5000}, 'result_size must be less than or equal to 1000'),
    ('get_mailbox', {'result_size': 'ten'}, 'result_size must be a whole number'),
    ('add_mailbox_permission', {'identity': 'a@b.example', 'trustee': 'c@b.example', 'permission': 'Owner'},
     "permission must be 'FullAccess'"),
    ('set_transport_rule_state', {'rule': 'r', 'enabled': 'maybe'}, 'enabled must be true or false'),
    ('get_message_trace', {}, 'Give a sender, a recipient or a message id'),
    ('get_message_trace', {**TRACE, 'start_date': '2026-01-01'}, 'Give both start and end, or neither'),
    ('get_message_trace', {**TRACE, 'start_date': '2026-01-01', 'end_date': '2026-02-01'}, 'at most 10 days'),
    ('get_message_trace', {**TRACE, 'start_date': '2026-01-02', 'end_date': '2026-01-01'}, 'end must be after start'),
    ('get_quarantine_messages', {'start_date': 'yesterday', 'end_date': '2026-01-01'}, 'start_date must be an ISO 8601'),
    ('release_quarantine_message', {'identity': 'x'}, 'identity must be a quarantine message identity'),
    ('get_accepted_domains', {'domain': 'not a domain'}, 'domain must be a domain name'),
    ('search_unified_audit_log', {'users': 'a@b.example, nobody'}, 'users must be an email address'),
    ('search_unified_audit_log', {'operations': ['bad name']}, 'operations has an invalid operation name'),
    (FREE_FORM, {'powerShellCommand': '  '}, 'powerShellCommand is required'),
])
def test_bad_input_is_refused_before_powershell_starts(operation, params, message, config, monkeypatch):
    monkeypatch.setattr(RUNNER.subprocess, 'run', lambda *a, **k: pytest.fail('PowerShell was started'))
    with pytest.raises(ConnectorError) as error:
        call(config, operation, params)
    assert message in str(error.value)


def test_inputs_reach_powershell_as_data(config, monkeypatch):
    seen = {}

    def run(argv, env, **_kwargs):
        seen.update(script=argv[-1], params=json.loads(env['EXO_PARAMS']))
        return subprocess.CompletedProcess(argv, 0, '', '')
    monkeypatch.setattr(RUNNER.subprocess, 'run', run)

    rule = "it's; Remove-Mailbox x"
    assert call(config, 'get_transport_rules', {'rule': rule}) == {'count': 0, 'items': []}
    assert seen['params'] == {'rule': rule} and rule not in seen['script']

    call(config, 'search_unified_audit_log', {'users': 'a@b.example, c@b.example', 'operations': '', 'result_size': '7'})
    sent = seen['params']
    assert (sent['users'], sent['operations'], sent['resultSize']) == (['a@b.example', 'c@b.example'], None, 7)
    assert re.match(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$', sent['startDate'])

    call(config, 'get_message_trace', {**TRACE, 'start_date': '2026-01-01T02:00:00+02:00', 'end_date': '2026-01-03'})
    assert (seen['params']['startDate'], seen['params']['endDate']) == ('2026-01-01T00:00:00Z', '2026-01-03T00:00:00Z')


@pytest.mark.parametrize('change, message', [
    ({'appID': 'x'}, 'App ID must be'),
    ({'certificatePath': ''}, 'Certificate Path is required'),
    ({'certificatePath': '/no/such.pem'}, 'Certificate file not found'),
    ({'tenantID': 'x'}, 'Tenant ID must be a GUID'),
    ({'organization': ''}, 'Organization (primary domain) or Tenant ID is required'),
    ({'timeoutSeconds': 'x'}, 'whole number'),
    ({'timeoutSeconds': '5'}, 'between 30 and 1800'),
    ({'pwshPath': '/no/such/pwsh'}, 'was not found'),
])
def test_configuration_errors(change, message, config):
    with pytest.raises(ConnectorError) as error:
        call({**config, **change}, 'get_accepted_domains')
    assert message in str(error.value)


def test_runner_failures(config, monkeypatch):
    def timeout(argv, **kwargs):
        raise subprocess.TimeoutExpired(argv, kwargs['timeout'])

    def prints(stdout):
        return lambda argv, **_kwargs: subprocess.CompletedProcess(argv, 0, stdout, '')

    monkeypatch.setattr(RUNNER.subprocess, 'run', timeout)
    with pytest.raises(ConnectorError, match='timed out after 60 seconds'):
        call(config, 'get_accepted_domains')
    monkeypatch.setattr(RUNNER.subprocess, 'run', prints('EXO_RESULT:{oops'))
    with pytest.raises(ConnectorError, match='not JSON'):
        call(config, 'get_accepted_domains')
    monkeypatch.setattr(RUNNER.subprocess, 'run', prints(''))
    with pytest.raises(ConnectorError, match='no accepted domain'):
        CONNECTOR.Exchange_online_powershell().check_health(config)
    with pytest.raises(ConnectorError, match='Unsupported operation'):
        call(config, 'nope')
