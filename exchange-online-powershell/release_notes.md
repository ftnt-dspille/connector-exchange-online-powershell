# Release notes

## Unreleased

- Every operation has a typed input model and a typed output model (`typed/models.py`, needs `pydantic`). The
  input models replace the hand-written validation, so some refusal messages are worded differently.
- `info.json` now has an output schema for every operation and a description for every parameter.
- Users and operations of the audit log search also accept text with commas between the values.
- PowerShell error messages no longer carry terminal color codes.
- Offline tests run the real connector against every recorded answer, on Python 3.9 and 3.12.
- Live status: every operation, reads and writes, has now returned a recorded answer from Exchange Online. The
  writes ran with the Exchange Administrator role on throwaway objects. This version's code has been run only
  against those recordings, not against a tenant. The playbooks have not been run live.

## 1.1.0

Typed operations for the common Exchange Online tasks, plus the free-form operation.

- Added 28 typed operations: mailbox get and statistics, mailbox permissions (Full Access, Send As,
  Send on Behalf) get, add and remove, mailbox forwarding get and clear, inbox rules get, disable
  and remove, mail flow rules get and enable or disable, message trace, quarantine list, release and
  delete, distribution groups and members get, add and remove, litigation hold, unified audit log
  search, mailbox auditing status, tenant allow/block list get, block and unblock sender, accepted
  domains and mail flow connectors.
- Every typed operation validates its inputs first and passes them to PowerShell as data (a JSON
  parameter block), never as text in the script. Write operations read the object back and return
  it as `readBack`, or as a `memberPresent`, `status` or `removed` field.
- Vendor and module errors are raised verbatim.
- There is no base-URL override: commands run through PowerShell and the Exchange Online module, which signs in itself, so the connector makes no HTTP call it could redirect to a mock server. Offline fixtures replace `pwsh` instead (`docs/MOCKS.md`).
- `execute_powershell_command` keeps its behaviour (any PowerShell text) and now carries a high-risk
  warning in its description and in the README.
- Configuration: removed the hard-coded `nginx` user, module directory and Rocky comment. Added
  optional **PowerShell Path**, **PowerShell Module Path** and **Timeout (seconds)**. **Tenant ID**
  is now used: it is the Organization when the Organization field is blank, and it is validated as a
  GUID when set. **Organization** is no longer required on its own.
- App ID and Certificate Path are validated before any PowerShell runs.
- Health check: checks the configuration, signs in, and runs `Get-AcceptedDomain`.
- Playbooks: seven use-case playbooks in **Sample - Exchange Online** (built from
  `playbooks/playbooks.yaml` with fsrpb).
- README: setup from nothing, configuration fields, a permission table for every operation.

Live status for 1.1.0 (updated):

- Live tested: install on a FortiSOAR lab appliance without a release (29 operations listed);
  PowerShell 7.7.1 and ExchangeOnlineManagement 3.11.1 installed for all users; configuration
  checks; validation refusals (bad identity, bad enum) through the connector; a typed operation
  reaches `Connect-ExchangeOnline`, which fails with the module error verbatim.
- Live tested against Exchange Online with certificate sign-in, from a workstation, with the app holding
  Exchange.ManageAsApp and the Global Reader directory role: the health check and 14 typed read
  operations returned data or an empty result (see the README table). `search_unified_audit_log` is refused
  for Global Reader ("not recognized as a name of a cmdlet"). A write cmdlet is refused the same way.
  Recorded outputs and errors are kept as offline fixtures (`tests/mockpack/pwsh/`, `docs/MOCKS.md`).
- Fixed in this pass, found by the live run: `Get-EXOMailbox` returns null for forwarding, litigation hold
  and audit fields unless they are named in `-Properties`, so `get_mailbox_forwarding` would have reported
  a forwarding mailbox as clean. The five mailbox bodies now name their properties. `get_mailbox_statistics`
  returns the mailbox size as text (the raw value serialized to an empty object).
- Not live tested: the write and destructive operations (the recording was read only).
- Playbooks: validated offline only (fsrpb validate, compile and graph). Not run live.

## 1.0.3

- Previous release: single free-form operation `execute_powershell_command`, certificate sign-in,
  hard-coded `nginx` user and module path. No README, no playbooks.
