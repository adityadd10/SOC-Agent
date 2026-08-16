"""The actual playbook/policy content this project's `knowledge_docs`
collection ingests (Module M21) — real, SOC-analyst-facing documents, not
placeholder text, written to cover exactly the attack shapes
`generator/domain/scenario_catalog.py` already simulates. Deliberately kept
here as plain Python constants (not a CMS, not a docs folder scanned at
runtime) — this project's document volume is small enough that "a Python
module is the source of truth" is the right amount of engineering, matching
`generator/infrastructure/fixtures.py`'s own precedent for hand-authored
reference content.

Structure per document: (slug, title, category, mitre_techniques, content).
`slug` seeds a stable UUID (`interfaces/workers/generate_seed_data_main.py`)
so re-generating the seed JSON doesn't churn every id on every run.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class SeedContent:
    slug: str
    title: str
    category: str
    mitre_techniques: tuple[str, ...]
    content: str


PLAYBOOKS: tuple[SeedContent, ...] = (
    SeedContent(
        slug="playbook-brute-force-authentication",
        title="Brute Force / Password Guessing Response",
        category="credential_access",
        mitre_techniques=("T1110", "T1110.001"),
        content="""
Purpose: Respond to repeated failed authentication attempts against a single
account, consistent with password guessing or credential stuffing (MITRE
T1110, Brute Force; T1110.001, Password Guessing).

Detection criteria: Multiple `logon_failed` / `console_login_failed` /
`auth_failed` events for the same account within a short window (minutes,
not hours), from one source IP or a small rotating set. A single failed
login is not this scenario — the repetition across several events is the
signal, which is why this pattern is intended to be caught by the
Correlation Agent looking across events, not by any single event's own
severity.

Investigation steps:
1. Confirm the failure count and window: how many attempts, over how long,
   from how many distinct source IPs.
2. Check whether any attempt in the burst eventually succeeded — a
   successful login immediately following a failure burst against the same
   account is materially higher risk than a burst that never succeeds.
3. Cross-reference the source IP(s) against threat intelligence
   (`threat_intel.ip_reputation` in the event's context). A known-malicious
   or unknown-reputation IP raises confidence this is not a legitimate user
   who mistyped a password.
4. Check the account's normal login hours and locations
   (`ActorContext.normal_login_hours`/`normal_locations`) — an attempt
   outside both is a second independent signal.

Containment actions:
- If any attempt succeeded: treat as a confirmed compromise, not a brute
  force attempt — force a credential reset and session invalidation for the
  account immediately, and escalate regardless of any other signal.
- If all attempts failed and the source is known-malicious: block the
  source IP(s) at the perimeter and rate-limit or temporarily lock the
  targeted account.
- If all attempts failed and the source reputation is unknown, and the
  account is not privileged: log and monitor; do not lock the account
  purely on unconfirmed reputation, since that itself is a denial-of-service
  vector against legitimate users.

Escalation criteria: Any successful login following a failure burst;
any burst targeting a privileged account (`ActorContext.is_privileged`);
any burst exceeding 10 attempts against a single account.
""".strip(),
    ),
    SeedContent(
        slug="playbook-compromised-account-impossible-travel",
        title="Compromised Account / Impossible Travel Response",
        category="initial_access",
        mitre_techniques=("T1078", "T1078.004"),
        content="""
Purpose: Respond to a successful authentication from a location and/or time
inconsistent with an account's established baseline (MITRE T1078, Valid
Accounts; T1078.004, Cloud Accounts).

Detection criteria: A successful login whose `geo.is_anomalous_location` is
true relative to the account's `normal_locations`, especially combined with
`geo.distance_from_normal_km` large enough that legitimate travel in the
elapsed time is implausible (the "impossible travel" name), or a login
outside the account's `normal_login_hours`.

Investigation steps:
1. Establish the elapsed time since the account's last-known-good location
   and compare against the distance implied by `geo.distance_from_normal_km`
   — a login from a `country` several thousand kilometers away within
   minutes of a login from home is not explainable by travel.
2. Check `threat_intel.ip_reputation` for the login's source IP.
3. Check whether the account is privileged (`ActorContext.is_privileged`)
   and which asset/environment the session subsequently touched
   (`AssetContext.criticality`/`environment`) — a compromised privileged
   account touching a `tier0` production asset is the most severe version
   of this scenario.
4. Check for any subsequent account-manipulation activity from the same
   session (new credentials created, permissions granted) — this scenario
   is frequently the first step of a longer intrusion, not the whole story.

Containment actions:
- Force session invalidation and a credential reset for the account.
- If MFA is not already required for this account, require it before the
  account is allowed to authenticate again.
- If a privileged account, review and, if necessary, revoke any
  permission/credential changes made during the anomalous session before
  the account is un-suspended.

Escalation criteria: Any anomalous login by a privileged account; any
anomalous login followed by account-manipulation activity; any anomalous
login whose source IP is independently known-malicious.
""".strip(),
    ),
    SeedContent(
        slug="playbook-privilege-escalation-credential-creation",
        title="Privilege Escalation & Unauthorized Credential Creation Response",
        category="privilege_escalation",
        mitre_techniques=("T1098", "T1098.001", "T1136.001", "T1136.003"),
        content="""
Purpose: Respond to an identity being granted broader permissions than its
normal baseline, or a new credential/account being created for persistence
(MITRE T1098, Account Manipulation; T1098.001, Additional Cloud Credentials;
T1136.001, Create Account: Local Account; T1136.003, Create Account: Cloud
Account).

Detection criteria: A policy/role grant, group membership change, or new
access key/local account creation where the *target* of the change is not
the identity that *requested* it, or where the grant is unusually broad
(e.g. an administrator-equivalent policy) relative to the requester's normal
scope.

Investigation steps:
1. Identify the requesting identity and the target identity/account — are
   they the same? A self-service, narrowly-scoped grant is routine; a grant
   to a *different* identity, or a broad grant, is not.
2. Check whether the requesting identity is itself privileged and whether
   this kind of grant is within its normal job function
   (`ActorContext.department`).
3. For new credentials/accounts: check whether the newly created identity
   has been used yet, and if so, what it has touched.
4. Check timing — permission grants and account creation outside business
   hours, or immediately following an anomalous login (see the impossible
   travel playbook), materially raise confidence this is malicious escalation
   rather than routine administration.

Containment actions:
- If the grant/creation is confirmed unauthorized: revoke the grant or
  disable the newly created account/credential immediately.
- Audit everything the affected permissions/credential touched between
  creation and revocation.
- Reset credentials for the requesting identity if its own account is
  suspected compromised (see the impossible travel and brute force
  playbooks).

Escalation criteria: Any administrator-equivalent grant to a non-administrator
identity; any new credential/account whose creator cannot be confirmed as
legitimate; any escalation immediately following a brute-force or
impossible-travel event against the same identity.
""".strip(),
    ),
    SeedContent(
        slug="playbook-log-tampering",
        title="Audit Log Tampering Response",
        category="defense_evasion",
        mitre_techniques=("T1562.008", "T1070.001", "T1070.002"),
        content="""
Purpose: Respond to an attempt to disable or clear audit logging — cloud
audit trails, Windows Security event logs, or Linux syslog/auditd (MITRE
T1562.008, Impair Defenses: Disable or Modify Cloud Logs; T1070.001,
Indicator Removal: Clear Windows Event Logs; T1070.002, Indicator Removal:
Clear Linux or Mac System Logs).

Detection criteria: Any event of this shape is treated as high severity by
rule, unconditionally, regardless of who performed it or the stated
justification — there is no legitimate routine reason to disable audit
logging outside a scheduled, pre-approved maintenance window. This is the
one scenario in this catalog where the *class* of event, not surrounding
context, is the entire signal.

Investigation steps:
1. Confirm whether the action falls within a documented, pre-approved
   maintenance window. If not, treat as intentional evidence destruction
   until proven otherwise.
2. Identify everything else the same identity/session did immediately
   before and after the logging change — an attacker disabling logging
   right before or after other suspicious activity is the expected pattern,
   not a coincidence.
3. Re-enable logging immediately if it is still disabled.
4. Determine the gap window (when logging was disabled to when it was
   re-enabled or discovered) and treat that window's absence of telemetry
   itself as a finding — the absence of logged activity during the gap is
   not evidence nothing happened.

Containment actions:
- Re-enable audit logging immediately.
- Suspend the identity/credential that performed the action pending
  investigation, unless it is confirmed to be legitimate scheduled
  maintenance.
- Preserve any available out-of-band telemetry (network logs, cloud
  provider control-plane logs from a separate account) covering the gap
  window, since the primary log source cannot be trusted for that period.

Escalation criteria: Always escalate. This playbook has no "routine, no
escalation needed" outcome outside a confirmed, pre-approved maintenance
window.
""".strip(),
    ),
    SeedContent(
        slug="playbook-process-execution-c2",
        title="Malicious Process Execution & C2 Communication Response",
        category="execution",
        mitre_techniques=("T1059", "T1059.001", "T1071", "T1071.004", "T1105"),
        content="""
Purpose: Respond to a suspicious scripting-interpreter process execution or
outbound network communication shaped like command-and-control traffic
(MITRE T1059, Command and Scripting Interpreter; T1059.001, PowerShell;
T1071, Application Layer Protocol; T1071.004, DNS; T1105, Ingress Tool
Transfer).

Detection criteria: A process execution with an encoded, obfuscated, or
otherwise non-standard command line (e.g. a base64-encoded PowerShell
payload, `certutil` used to fetch a remote file), or a firewall/DNS event
whose destination matches known C2 infrastructure or exhibits C2-like
characteristics (an unusual query type, a connection to a non-standard port
on an otherwise-unremarkable host).

Investigation steps:
1. For process execution: decode/inspect the command line if possible.
   Determine the parent process — a scripting interpreter launched by an
   unexpected parent (e.g. an office application, a browser) is a stronger
   signal than one launched interactively by a known administrator.
2. For network activity: check `threat_intel.ip_reputation` /
   `known_malicious` for the destination. A `malicious` verdict combined
   with an unusual port or protocol is high-confidence C2.
3. Identify the host and the logged-in user at the time of the event
   (`AssetContext`, `ActorContext`) — is this a workstation or a server, and
   does its normal role plausibly explain this traffic?
4. Look for a temporal link between the process execution and the network
   activity — a suspicious process launch followed shortly by a connection
   to a known-bad destination from the same host is the canonical
   execution-then-C2 chain this playbook exists for.

Containment actions:
- Isolate the affected host from the network pending investigation.
- Block the destination IP/domain at the perimeter if not already blocked.
- Capture the running process and any dropped files for analysis before
  remediation, rather than terminating first and losing that evidence.
- Re-image or fully remediate the host once analysis is complete — do not
  assume killing the process alone is sufficient.

Escalation criteria: Any confirmed connection to known-malicious
infrastructure; any encoded/obfuscated command line on a server (as opposed
to a workstation); any case where the execution-then-C2 chain is confirmed.
""".strip(),
    ),
)

POLICIES: tuple[SeedContent, ...] = (
    SeedContent(
        slug="policy-privileged-access-management",
        title="Privileged Access Management Policy",
        category="access_control",
        mitre_techniques=("T1078", "T1098", "T1136.003"),
        content="""
Scope: This policy governs accounts flagged `is_privileged` in the user
directory and any permission grant, credential creation, or authentication
event associated with them.

Baseline expectations: Privileged accounts are expected to authenticate
from their established normal locations and login hours
(`ActorContext.normal_locations`/`normal_login_hours`) more consistently
than non-privileged accounts — deviation from baseline for a privileged
account is treated as higher risk than the identical deviation for a
non-privileged one, all else equal, because the blast radius of a
compromised privileged credential is larger.

Permission grants: Any grant of administrator-equivalent access must
originate from a request by an identity already holding equivalent access,
during business hours, and is expected to be a deliberate, individually
justifiable action rather than a routine, high-frequency occurrence. A
privileged-access grant that does not fit this shape is handled under the
Privilege Escalation & Unauthorized Credential Creation Response playbook.

Credential lifecycle: New credentials (access keys, service account keys)
created for a privileged identity by a *different* identity are treated as
a priority investigation, not routine administration, regardless of stated
justification, until confirmed.

Audit logging: Audit logging covering privileged-account activity is
never to be disabled or modified outside a documented, pre-approved
maintenance window. Any such action is handled under the Audit Log
Tampering Response playbook and treated as high severity unconditionally.

Review cadence: This policy's applicability list (which accounts are
flagged `is_privileged`) is reviewed whenever the user directory changes;
this document itself is reviewed at each major version of the platform's
risk-scoring rules, since the weighting given to "privileged account
involved" as a risk factor is one of this policy's downstream consumers.
""".strip(),
    ),
)
