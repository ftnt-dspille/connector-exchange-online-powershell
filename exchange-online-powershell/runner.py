"""Shared Exchange Online PowerShell runner.

Every operation runs the same fixed script: connect with the app certificate,
run one body, print one JSON result line, disconnect. User values never enter
the script text. They travel as a JSON document in the EXO_PARAMS environment
variable and the script reads them with ConvertFrom-Json, so a quote or a
semicolon in a mailbox name cannot change what the script does.

The free-form operation (execute_powershell_command) is the one exception: it
runs the caller's text as a script block (EXO_COMMAND). It is documented as
high risk and runs with the app's Exchange role.
"""
import json
import os
import re
import subprocess

from connectors.core.connector import get_logger, ConnectorError
from .constants import LOGGER_NAME

logger = get_logger(LOGGER_NAME)

RESULT_MARKER = 'EXO_RESULT:'
DEFAULT_TIMEOUT = 300
GUID_RE = r'^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$'

PREAMBLE = r'''
$ErrorActionPreference = 'Stop'
if ($env:EXO_MODULE_PATH -and ($env:PSModulePath -notlike "*$($env:EXO_MODULE_PATH)*")) {
    $env:PSModulePath = $env:EXO_MODULE_PATH + [System.IO.Path]::PathSeparator + $env:PSModulePath
}
Import-Module ExchangeOnlineManagement -ErrorAction Stop
$p = $env:EXO_PARAMS | ConvertFrom-Json
$cert = [System.Security.Cryptography.X509Certificates.X509Certificate2]::CreateFromPemFile($env:EXO_CERT_PATH)
Connect-ExchangeOnline -AppId $env:EXO_APP_ID -Certificate $cert -Organization $env:EXO_ORGANIZATION -ShowBanner:$false -ErrorAction Stop

function ToUtc([string]$s) {
    [datetime]::Parse($s, [System.Globalization.CultureInfo]::InvariantCulture, [System.Globalization.DateTimeStyles]::AdjustToUniversal)
}

function Get-MbxPerms([string]$id) {
    [pscustomobject]@{
        mailbox      = $id
        fullAccess   = @(Get-EXOMailboxPermission -Identity $id | Where-Object { $_.User -notlike 'NT AUTHORITY\SELF' -and $_.IsInherited -eq $false } | Select-Object User, AccessRights)
        sendAs       = @(Get-EXORecipientPermission -Identity $id | Where-Object { $_.Trustee -notlike 'NT AUTHORITY\SELF' } | Select-Object Trustee, AccessRights)
        sendOnBehalf = @((Get-Mailbox -Identity $id).GrantSendOnBehalfTo)
    }
}

try {
    $result = & { __BODY__ }
    $json = ConvertTo-Json -InputObject @($result) -Depth 6 -Compress
    Write-Output ('EXO_RESULT:' + $json)
}
finally {
    Disconnect-ExchangeOnline -Confirm:$false -ErrorAction SilentlyContinue | Out-Null
}
'''


def _text_setting(config, key, default=''):
    value = config.get(key)
    if value is None:
        return default
    return str(value).strip() or default


def read_settings(config):
    """Read and check the configuration. Returns the values the runner needs."""
    app_id = _text_setting(config, 'appID')
    if not re.match(GUID_RE, app_id):
        raise ConnectorError('App ID must be the application (client) ID GUID of the Entra app registration')

    cert_path = _text_setting(config, 'certificatePath')
    if not cert_path:
        raise ConnectorError('Certificate Path is required (PEM file with the certificate and its private key)')
    if not os.path.isfile(cert_path):
        raise ConnectorError('Certificate file not found at: {}'.format(cert_path))
    if not os.access(cert_path, os.R_OK):
        raise ConnectorError('Certificate file is not readable by the FortiSOAR service user: {}'.format(cert_path))

    tenant_id = _text_setting(config, 'tenantID')
    if tenant_id and not re.match(GUID_RE, tenant_id):
        raise ConnectorError('Tenant ID must be a GUID when set')

    # Organization is the primary domain (contoso.onmicrosoft.com). The tenant GUID also works
    # for app-only sign-in, so it is the fallback when the domain is left blank.
    organization = _text_setting(config, 'organization') or tenant_id
    if not organization:
        raise ConnectorError('Organization (primary domain) or Tenant ID is required')

    try:
        timeout = int(_text_setting(config, 'timeoutSeconds', str(DEFAULT_TIMEOUT)))
    except ValueError:
        raise ConnectorError('Timeout (seconds) must be a whole number')
    if timeout < 30 or timeout > 1800:
        raise ConnectorError('Timeout (seconds) must be between 30 and 1800')

    return {
        'app_id': app_id,
        'cert_path': cert_path,
        'organization': organization,
        'pwsh': _text_setting(config, 'pwshPath', 'pwsh'),
        'module_path': _text_setting(config, 'powershellModulePath'),
        'timeout': timeout,
    }


def run_script(config, body, params=None, command=None):
    """Run one body. Returns the parsed JSON result (a list, possibly empty)."""
    settings = read_settings(config)
    script = PREAMBLE.replace('__BODY__', body)
    env = dict(os.environ)
    env.update({
        'EXO_APP_ID': settings['app_id'],
        'EXO_CERT_PATH': settings['cert_path'],
        'EXO_ORGANIZATION': settings['organization'],
        'EXO_MODULE_PATH': settings['module_path'],
        'EXO_PARAMS': json.dumps(params or {}),
        'EXO_COMMAND': command or '',
    })
    try:
        proc = subprocess.run(
            [settings['pwsh'], '-NoProfile', '-NonInteractive', '-Command', script],
            capture_output=True, text=True, env=env, timeout=settings['timeout'], check=False,
        )
    except FileNotFoundError:
        raise ConnectorError('PowerShell (pwsh) was not found at "{}". Install PowerShell 7 or set Pwsh Path.'.format(settings['pwsh']))
    except subprocess.TimeoutExpired:
        raise ConnectorError('Exchange Online command timed out after {} seconds'.format(settings['timeout']))

    if proc.returncode != 0:
        # Vendor and module errors are passed through as written, without PowerShell's color codes.
        message = (proc.stderr or '').strip() or (proc.stdout or '').strip() or 'exit code {}'.format(proc.returncode)
        message = re.sub(r'\x1b\[[0-9;]*m', '', message)
        logger.error('Exchange Online PowerShell failed (exit {})'.format(proc.returncode))
        raise ConnectorError(message)

    for line in (proc.stdout or '').splitlines():
        if line.startswith(RESULT_MARKER):
            try:
                data = json.loads(line[len(RESULT_MARKER):])
            except json.JSONDecodeError:
                raise ConnectorError('Exchange Online returned a result that is not JSON')
            return data if isinstance(data, list) else [data]
    # No result line: the body produced no output (for example a command with nothing to return).
    return []
