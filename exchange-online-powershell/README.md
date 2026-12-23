# Exchange Online PowerShell (Certificate Based)

FortiSOAR connector for Exchange Online. It signs in as an Entra app with a certificate
(app-only, no user password or MFA) and runs Exchange Online PowerShell cmdlets through
`pwsh` and the ExchangeOnlineManagement module.

It has 28 typed operations (mailboxes, permissions, forwarding, inbox and mail flow rules,
message trace, quarantine, distribution groups, litigation hold, unified audit log, mailbox
auditing, tenant allow/block list, accepted domains, connectors) and one free-form operation.

> **Read this first.** The free-form operation `execute_powershell_command` runs any PowerShell
> text with the app's Exchange role. It is not allow-listed, by design. Anyone who can run it
> can run any cmdlet that the app's role groups allow, including destructive ones. Give the
> app a least-privilege role group, and never build the command text from alert fields or other
> untrusted input. See [Free-form operation](#free-form-operation-high-risk).

## Requirements

- FortiSOAR with outbound access to `login.microsoftonline.com` and `outlook.office365.com`.
- PowerShell 7 (`pwsh`) on every FortiSOAR node that runs the connector.
- The `ExchangeOnlineManagement` module (3.x), installed for all users.
- An Entra tenant with Exchange Online and an admin who can create app registrations and assign
  Exchange role groups.

### Install PowerShell and the module (per FortiSOAR node)

Use the Microsoft package repository for your OS. On Rocky or RHEL 9:

```sh
sudo rpm --import https://packages.microsoft.com/keys/microsoft.asc
sudo curl -sSL https://packages.microsoft.com/config/rhel/9/prod.repo -o /etc/yum.repos.d/microsoft-prod.repo
sudo dnf install -y powershell
sudo pwsh -NoProfile -Command "Set-PSRepository -Name PSGallery -InstallationPolicy Trusted; Install-Module ExchangeOnlineManagement -Scope AllUsers -Force"
```

`-Scope AllUsers` puts the module in `/usr/local/share/powershell/Modules`, which the
FortiSOAR integration workers can read. Check with `pwsh -NoProfile -Command "Get-Module -ListAvailable ExchangeOnlineManagement"`.

## Setup from nothing

### 1. Register an Entra app

1. Entra admin center > **Identity** > **Applications** > **App registrations** > **New registration**.
   Single tenant. Name it, for example `FortiSOAR Exchange`.
2. On the app's **Overview** page, copy:
   - **Application (client) ID** into the connector field **App ID**.
   - **Directory (tenant) ID** into **Tenant ID** (optional, see Organization below).

### 2. Grant the Exchange application permission

1. App > **API permissions** > **Add a permission** > **APIs my organization uses** > search
   **Office 365 Exchange Online**.
2. **Application permissions** > **Exchange.ManageAsApp** > **Add permissions**.
3. **Grant admin consent for <tenant>**.

`Exchange.ManageAsApp` lets the app connect to Exchange Online PowerShell. It does not by itself
allow any cmdlet. What a cmdlet can do is decided by the Exchange role group assigned in step 5.

### 3. Create the certificate and upload the public part

Run this on a secure admin workstation, not on the FortiSOAR node. The private key does not need
to leave the machine that makes it, only the PEM file that goes to the node.

```sh
openssl req -x509 -newkey rsa:2048 -nodes -keyout key.pem -out cert.pem -days 730 -subj "/CN=fortisoar-exchange"
```

1. App > **Certificates & secrets** > **Certificates** > **Upload certificate**, choose `cert.pem`.
2. Make one PEM file that holds the certificate and the private key:
   `cat cert.pem key.pem > exo-cert.pem`. Then delete `key.pem` and `cert.pem` from the
   workstation once the PEM is on the node.
3. Copy `exo-cert.pem` to the FortiSOAR node at a path the integration workers can read, for
   example `/opt/fortisoar-secrets/exo-cert.pem` with owner root and mode `0644`, or group-readable
   by the workers (`fsr-integrations`, `nginx`). Put the path in **Certificate Path**.

The certificate is not a password, but treat the PEM like a key: restrict who can read the
directory on the node, and rotate it before it expires.

### 4. Give the app an Exchange role

There are two ways. Pick one.

**Option A: an Entra directory role on the app's service principal (tested live for reads).**
Entra admin center > **Roles & admins** > the role > **Add assignments** > **Select member(s)** >
choose the app (its enterprise application, type Enterprise application) > **Next** > assignment
type **Active** (an eligible assignment does not apply to an app) > enter a justification > **Assign**.
No Exchange PowerShell is needed for this option, and no `New-ServicePrincipal` step.

- Read only: **Global Reader**. It was tested live and covers every read operation in the table
  below except `search_unified_audit_log` (see the table).
- Reads and writes: **Exchange Administrator**. Broader than most use cases need, so prefer
  Option B role groups once you know which operations you use.
- Allow a few minutes after the assignment before the first sign-in works.

**Option B: Exchange role groups (not tested live).**

The app needs a service principal object in Exchange Online, then a role group. Run this as an
Exchange admin, with the ExchangeOnlineManagement module:

```powershell
Connect-ExchangeOnline -Organization <contoso.onmicrosoft.com>

# ObjectId is the Object ID of the Enterprise application (service principal) for the app,
# found under Entra > Enterprise applications > the app > Overview. It is not the app registration's ID.
New-ServicePrincipal -AppId <application-client-id> -ObjectId <enterprise-app-object-id> -DisplayName fortisoar-exchange

# Add the service principal to role groups. Start with least privilege (see the permission table).
Add-RoleGroupMember -Identity "View-Only Recipients" -Member fortisoar-exchange
Add-RoleGroupMember -Identity "View-Only Configuration" -Member fortisoar-exchange
```

In the Exchange admin center you can also open **Roles** > **Admin roles**, choose the role group,
and add the service principal, if your tenant shows that option. This path is not tested live,
so check the result with `Get-RoleGroupMember "<role group>"`.

Assign only the role groups your use cases need. Role group names come from your tenant
(`Get-RoleGroup`).

### 5. Configure the connector

Create a configuration (the name is yours) with these fields:

| Field | Required | Where the value comes from |
|---|---|---|
| **Tenant ID** | No | Entra > app registration > Overview > Directory (tenant) ID. Used as the Organization if that is blank. |
| **App ID** | Yes | Entra > app registration > Overview > Application (client) ID. |
| **Certificate Path** | Yes | Path on the FortiSOAR node to the PEM file with the certificate and its private key (step 3). |
| **Organization** | Yes, unless Tenant ID is set | Primary domain of the tenant, for example `contoso.onmicrosoft.com`. Entra > Overview > Primary domain. The tenant GUID also works for app-only sign-in. |
| **PowerShell Path** | No (default `pwsh`) | Full path to `pwsh` if it is not on the integration worker's PATH. |
| **PowerShell Module Path** | No | Extra module directory to add to `PSModulePath`, for example `/usr/local/share/powershell/Modules`. Leave blank if the default search path finds the module. |
| **Timeout (seconds)** | No (default 300) | Per-operation time limit, 30 to 1800. |

No secret is stored in the configuration: the certificate stays in its file on the node.

Run the healthcheck. It checks the fields, signs in with the certificate, and runs
`Get-AcceptedDomain`, which needs `View-Only Configuration` (or a role that includes it).

## Operations and the permission each one needs

Permissions are Exchange role groups, the same for every operation that uses them. The
**Basis** column says how each was worked out:

- **inferred**: from the cmdlet's documented purpose and the usual role group for it. Not checked
  against a live tenant. Confirm it with `Get-ManagementRoleAssignment` in your tenant before you
  rely on it.
- **live**: seen working in a live run with the Global Reader directory role (Option A above). Writes were
  run live with the Exchange Administrator directory role, on throwaway objects. That role is broader than
  the role group named in the row, so the role group itself stays inferred.

| Operation | Cmdlets | Access | Exchange role group (basis: inferred) | Run live with Global Reader |
|---|---|---|---|---|
| `get_mailbox` | Get-EXOMailbox | read | View-Only Recipients | yes |
| `get_mailbox_statistics` | Get-EXOMailboxStatistics | read | View-Only Recipients | yes |
| `get_mailbox_permissions` | Get-EXOMailboxPermission, Get-EXORecipientPermission, Get-Mailbox | read | View-Only Recipients | yes |
| `add_mailbox_permission` | Add-MailboxPermission, Add-RecipientPermission, Set-Mailbox | write | Recipient Management | no: a write; run live with Exchange Administrator |
| `remove_mailbox_permission` | Remove-MailboxPermission, Remove-RecipientPermission, Set-Mailbox | write | Recipient Management | no: a write; run live with Exchange Administrator |
| `get_mailbox_forwarding` | Get-EXOMailbox | read | View-Only Recipients | yes |
| `clear_mailbox_forwarding` | Set-Mailbox | write | Recipient Management | no: a write; run live with Exchange Administrator |
| `get_inbox_rules` | Get-InboxRule | read | Mail Recipients | yes |
| `disable_inbox_rule` | Disable-InboxRule | write | Mail Recipients | no: a write; run live with Exchange Administrator |
| `remove_inbox_rule` | Remove-InboxRule | destructive | Mail Recipients | no: a write; run live with Exchange Administrator |
| `get_transport_rules` | Get-TransportRule | read | View-Only Configuration | yes |
| `set_transport_rule_state` | Enable-TransportRule, Disable-TransportRule | write | Transport Rules (or Organization Management) | no: a write; run live with Exchange Administrator |
| `get_message_trace` | Get-MessageTraceV2 | read | Message Tracking | yes |
| `get_quarantine_messages` | Get-QuarantineMessage | read | Quarantine | yes |
| `release_quarantine_message` | Release-QuarantineMessage | write | Quarantine | no: a write; run live with Exchange Administrator |
| `delete_quarantine_message` | Delete-QuarantineMessage | destructive | Quarantine | no: a write; run live with Exchange Administrator |
| `get_distribution_groups` | Get-DistributionGroup | read | View-Only Recipients | yes |
| `get_distribution_group_members` | Get-DistributionGroupMember | read | View-Only Recipients | yes |
| `add_distribution_group_member` | Add-DistributionGroupMember | write | Distribution Groups | no: a write; run live with Exchange Administrator |
| `remove_distribution_group_member` | Remove-DistributionGroupMember | write | Distribution Groups | no: a write; run live with Exchange Administrator |
| `set_litigation_hold` | Set-Mailbox (LitigationHoldEnabled) | write | Recipient Management | no: a write; run live with Exchange Administrator |
| `search_unified_audit_log` | Search-UnifiedAuditLog | read | View-Only Audit Logs | no: the cmdlet is not available to Global Reader ("is not recognized as a name of a cmdlet"); needs View-Only Audit Logs or an audit role |
| `get_mailbox_audit_status` | Get-EXOMailbox | read | View-Only Recipients | yes |
| `get_tenant_block_list` | Get-TenantAllowBlockListItems | read | Security Reader (or View-Only Organization Management) | yes |
| `block_sender` | Get-TenantAllowBlockListItems, New-TenantAllowBlockListItems | write | Organization Management (or Security Administrator) | no: a write; run live with Exchange Administrator |
| `unblock_sender` | Get-TenantAllowBlockListItems, Remove-TenantAllowBlockListItems | destructive | Organization Management (or Security Administrator) | no: a write; run live with Exchange Administrator |
| `get_accepted_domains` | Get-AcceptedDomain | read | View-Only Configuration | yes |
| `get_connectors` | Get-InboundConnector, Get-OutboundConnector | read | View-Only Configuration | yes |
| healthcheck | Get-AcceptedDomain | read | View-Only Configuration | yes |
| `execute_powershell_command` | whatever the text calls | depends on the text | every role group the app is in (see the warning) | yes for read commands; a write cmdlet is refused the same way |

Least-privilege sets:

- **Read only**: View-Only Recipients, View-Only Configuration, View-Only Audit Logs, Message
  Tracking, Security Reader, Quarantine (read is part of its scope).
- **Responder** (adds the writes you use): Recipient Management, Mail Recipients, Transport Rules,
  Distribution Groups, Quarantine, Organization Management only if you need tenant block list writes.

Read and write permissions are separate on purpose. Give a customer only the operations their
playbooks use.

## Sample playbooks

The collection **Sample - Exchange Online** (`playbooks/playbooks.yaml`, compiled into
`playbooks/playbooks.json`) holds seven use cases that together call every typed operation:

| Use case | Operations used |
|---|---|
| BEC response on one mailbox | get_mailbox, get_mailbox_forwarding, get_inbox_rules, set_litigation_hold, clear_mailbox_forwarding, disable_inbox_rule, remove_inbox_rule |
| Trace a message and act on quarantine | get_message_trace, get_quarantine_messages, release_quarantine_message, delete_quarantine_message |
| Audit and remove a mailbox permission | get_mailbox_permissions, add_mailbox_permission, remove_mailbox_permission |
| Enable or disable a mail flow rule | get_accepted_domains, get_connectors, get_transport_rules, set_transport_rule_state |
| Audit log and mailbox activity for a user | get_mailbox_statistics, get_mailbox_audit_status, search_unified_audit_log |
| Block or unblock a sender on the tenant list | get_tenant_block_list, block_sender, unblock_sender |
| Add or remove a distribution group member | get_distribution_groups, get_distribution_group_members, add_distribution_group_member, remove_distribution_group_member |

Each playbook reads the state back after a change, writes a plain-language `summary` variable,
stops at a refusal path with a reason, and puts every destructive step behind an analyst approval
(manual input). The free-form operation is not used by any playbook.

**Live status:** the playbooks are validated offline only (fsrpb validate, compile and graph). See
the release notes.

## Free-form operation (high risk)

`execute_powershell_command` takes PowerShell text and runs it as a script block after the
connection is made. This is by design: Dylan chose to keep it free-form and document the risk,
not to allow-list it.

- It runs with the app's Exchange role groups. Any cmdlet those groups allow can run, including
  `Remove-Mailbox`, `Set-TransportRule` and `Remove-DistributionGroup` if the role allows them.
- The connector does not parse, filter or restrict the text. A playbook that builds the text from
  an alert field can be turned into a command by whoever controls that field.
- Anyone who can run the action can run any cmdlet in the app's role.

Mitigations: keep the app's role groups to read only unless the use case needs writes; do not
give the app a role group such as Organization Management for this operation; do not build
the text from untrusted input; keep this operation out of automatic playbooks; review who can
run it in the FortiSOAR role settings.

Every typed operation avoids this: user values travel as data (a JSON parameter block read by the
script), never as text in the script, and are validated first (email, GUID, mailbox alias,
domain, date, enum, length).

## Troubleshooting

| Message | Meaning and fix |
|---|---|
| `App ID must be the application (client) ID GUID ...` | Copy the Application (client) ID from the app Overview page. |
| `Certificate file not found` / `not readable` | Check the path on the node, and that the integration workers can read the file. |
| `PowerShell (pwsh) was not found` | Install PowerShell 7 or set **PowerShell Path**. |
| `AADSTS700027 ... certificate ... is not registered on application` | The certificate in the PEM is not the one uploaded to the app. Upload this certificate's public part, or point **Certificate Path** at the right PEM. |
| `AADSTS700016 Application with identifier ... was not found` | Wrong **App ID**, or the app is in another tenant. |
| `AADSTS90002 Tenant ... not found` | Wrong **Organization** (use the primary domain or the tenant GUID). |
| `The term 'X' is not recognized as a name of a cmdlet` | The app's role does not expose that cmdlet (a role is missing, not a typo). Assign a role that includes it. |
| `Import-Module ... ExchangeOnlineManagement` not found | Install the module for all users (see Requirements), or set **PowerShell Module Path**. |
| Errors from Exchange Online (text is passed through verbatim) | Read the message. Common causes: the service principal is missing in Exchange (step 4), the role group does not include the cmdlet, or the certificate does not match the app. |
| `The SSL connection could not be established` | The node cannot reach Microsoft sign-in. Check outbound DNS and proxy rules for `login.microsoftonline.com` and `outlook.office365.com`. |
| `Timeout` | Raise **Timeout (seconds)**, or narrow the query (for example a shorter trace window). |

## Offline testing with a fake pwsh

`tests/mockpack/pwsh/` holds recorded fixtures and a fake `pwsh` that answers from them, so every operation can run
with no tenant. `python -m pytest` at the repository root runs the real connector against every recorded answer, and
GitHub runs the same tests on every push.

## Files

- `connector.py`, `operations.py`: typed operations and the operation table.
- `typed/models.py`: the input and output model of every operation. Inputs are validated by these models, and the
  parameter descriptions and output schemas in `info.json` come from them (`python tools/sync_info.py`).
- `runner.py`: builds the fixed PowerShell script, checks settings, runs `pwsh` with an argument list (no shell).
- `execute_powershell_command.py`: the free-form operation.
- `playbooks/playbooks.yaml`: sample playbook source (build with fsrpb).
- `release_notes.md`: change history and what is live tested.

The exact permission each operation needs, with the requests it makes: [docs/permissions.md](docs/permissions.md).
