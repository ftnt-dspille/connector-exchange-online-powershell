# Permissions per operation: Exchange Online PowerShell (Certificate Based)

Each row is derived from the requests this operation makes (recorded against a real tenant, see `tests/mockpack`) matched to Microsoft's published endpoint-to-permission map. Admin consent is required for application permissions.

| Operation | Calls | Application permission (client credentials) | Delegated permission |
|---|---|---|---|
| Get mailbox (`get_mailbox`) | n/a | Exchange.ManageAsApp plus an Exchange role group or Entra directory role on the app; what a cmdlet may do is decided by that role, see the README | n/a |
| Get mailbox statistics (`get_mailbox_statistics`) | n/a | Exchange.ManageAsApp plus an Exchange role group or Entra directory role on the app; what a cmdlet may do is decided by that role, see the README | n/a |
| Get mailbox permissions (`get_mailbox_permissions`) | n/a | Exchange.ManageAsApp plus an Exchange role group or Entra directory role on the app; what a cmdlet may do is decided by that role, see the README | n/a |
| Add mailbox permission (`add_mailbox_permission`) | n/a | Exchange.ManageAsApp plus an Exchange role group or Entra directory role on the app; what a cmdlet may do is decided by that role, see the README | n/a |
| Remove mailbox permission (`remove_mailbox_permission`) | n/a | Exchange.ManageAsApp plus an Exchange role group or Entra directory role on the app; what a cmdlet may do is decided by that role, see the README | n/a |
| Get mailbox forwarding (`get_mailbox_forwarding`) | n/a | Exchange.ManageAsApp plus an Exchange role group or Entra directory role on the app; what a cmdlet may do is decided by that role, see the README | n/a |
| Clear mailbox forwarding (`clear_mailbox_forwarding`) | n/a | Exchange.ManageAsApp plus an Exchange role group or Entra directory role on the app; what a cmdlet may do is decided by that role, see the README | n/a |
| Get inbox rules (`get_inbox_rules`) | n/a | Exchange.ManageAsApp plus an Exchange role group or Entra directory role on the app; what a cmdlet may do is decided by that role, see the README | n/a |
| Disable inbox rule (`disable_inbox_rule`) | n/a | Exchange.ManageAsApp plus an Exchange role group or Entra directory role on the app; what a cmdlet may do is decided by that role, see the README | n/a |
| Remove inbox rule (`remove_inbox_rule`) | n/a | Exchange.ManageAsApp plus an Exchange role group or Entra directory role on the app; what a cmdlet may do is decided by that role, see the README | n/a |
| Get mail flow rules (`get_transport_rules`) | n/a | Exchange.ManageAsApp plus an Exchange role group or Entra directory role on the app; what a cmdlet may do is decided by that role, see the README | n/a |
| Enable or disable mail flow rule (`set_transport_rule_state`) | n/a | Exchange.ManageAsApp plus an Exchange role group or Entra directory role on the app; what a cmdlet may do is decided by that role, see the README | n/a |
| Get message trace (`get_message_trace`) | n/a | Exchange.ManageAsApp plus an Exchange role group or Entra directory role on the app; what a cmdlet may do is decided by that role, see the README | n/a |
| Get quarantined messages (`get_quarantine_messages`) | n/a | Exchange.ManageAsApp plus an Exchange role group or Entra directory role on the app; what a cmdlet may do is decided by that role, see the README | n/a |
| Release quarantined message (`release_quarantine_message`) | n/a | Exchange.ManageAsApp plus an Exchange role group or Entra directory role on the app; what a cmdlet may do is decided by that role, see the README | n/a |
| Delete quarantined message (`delete_quarantine_message`) | n/a | Exchange.ManageAsApp plus an Exchange role group or Entra directory role on the app; what a cmdlet may do is decided by that role, see the README | n/a |
| Get distribution groups (`get_distribution_groups`) | n/a | Exchange.ManageAsApp plus an Exchange role group or Entra directory role on the app; what a cmdlet may do is decided by that role, see the README | n/a |
| Get distribution group members (`get_distribution_group_members`) | n/a | Exchange.ManageAsApp plus an Exchange role group or Entra directory role on the app; what a cmdlet may do is decided by that role, see the README | n/a |
| Add distribution group member (`add_distribution_group_member`) | n/a | Exchange.ManageAsApp plus an Exchange role group or Entra directory role on the app; what a cmdlet may do is decided by that role, see the README | n/a |
| Remove distribution group member (`remove_distribution_group_member`) | n/a | Exchange.ManageAsApp plus an Exchange role group or Entra directory role on the app; what a cmdlet may do is decided by that role, see the README | n/a |
| Set litigation hold (`set_litigation_hold`) | n/a | Exchange.ManageAsApp plus an Exchange role group or Entra directory role on the app; what a cmdlet may do is decided by that role, see the README | n/a |
| Search unified audit log (`search_unified_audit_log`) | n/a | Exchange.ManageAsApp plus an Exchange role group or Entra directory role on the app; what a cmdlet may do is decided by that role, see the README | n/a |
| Get mailbox auditing status (`get_mailbox_audit_status`) | n/a | Exchange.ManageAsApp plus an Exchange role group or Entra directory role on the app; what a cmdlet may do is decided by that role, see the README | n/a |
| Get tenant allow/block list (`get_tenant_block_list`) | n/a | Exchange.ManageAsApp plus an Exchange role group or Entra directory role on the app; what a cmdlet may do is decided by that role, see the README | n/a |
| Block sender (`block_sender`) | n/a | Exchange.ManageAsApp plus an Exchange role group or Entra directory role on the app; what a cmdlet may do is decided by that role, see the README | n/a |
| Unblock sender (`unblock_sender`) | n/a | Exchange.ManageAsApp plus an Exchange role group or Entra directory role on the app; what a cmdlet may do is decided by that role, see the README | n/a |
| Get accepted domains (`get_accepted_domains`) | n/a | Exchange.ManageAsApp plus an Exchange role group or Entra directory role on the app; what a cmdlet may do is decided by that role, see the README | n/a |
| Get mail flow connectors (`get_connectors`) | n/a | Exchange.ManageAsApp plus an Exchange role group or Entra directory role on the app; what a cmdlet may do is decided by that role, see the README | n/a |
| Execute PowerShell Command (free-form, high risk) (`execute_powershell_command`) | `POST /adminapi/beta/{id}/invokecommand` | Exchange.ManageAsApp plus an Exchange role group or Entra directory role on the app; what a cmdlet may do is decided by that role, see the README | n/a |

Bold permissions are the least privileged Microsoft lists for that call; any other permission listed beside it also works. Grant the narrowest set for the operations you use, then give admin consent.
