"""Concrete Scenario instances (domain/scenario.py's Scenario, populated) that
the generators reference for malicious events. A shared catalog — not one-off
Scenario() calls inside each generator — so the same scenario_id groups
correlated events across sources correctly, and so Module M36's evaluation
harness has one place to look up "what technique was scenario X actually
simulating."

Module M13 (cloud) defined the first 4. Module M14 (host/network) deliberately
**reuses** `LOGGING_DISABLED` (a Windows "clear event log" is the same story
as an AWS "StopLogging" — an attacker covering tracks, just on a different
system) rather than inventing a Windows-only variant, and adds 3 new ones for
attack shapes cloud sources don't really have: brute force, malicious process
execution, and C2 network communication.
"""

from __future__ import annotations

from soc_platform.generator.domain.scenario import Scenario
from soc_platform.shared_kernel.domain.value_objects import MitreTechniqueId

IMPOSSIBLE_TRAVEL_LOGIN = Scenario(
    scenario_id="impossible_travel_login",
    name="Impossible travel login",
    technique_ids=(MitreTechniqueId("T1078"), MitreTechniqueId("T1078.004")),
    description=(
        "A successful authentication from a location inconsistent with the "
        "account's known-normal country, at an unusual hour — Valid Accounts, "
        "Cloud Accounts sub-technique."
    ),
)

LOGGING_DISABLED = Scenario(
    scenario_id="logging_disabled",
    name="Audit logging disabled or cleared",
    technique_ids=(
        MitreTechniqueId("T1562.008"),
        MitreTechniqueId("T1070.001"),
        MitreTechniqueId("T1070.002"),
    ),
    description=(
        "An attempt to stop/delete cloud audit logging (CloudTrail/Activity "
        "Log/Audit Log — Impair Defenses: Disable Cloud Logs), clear a "
        "Windows host's Security log (Indicator Removal: Clear Windows Event "
        "Logs), or stop/clear a Linux host's syslog/auditd (Indicator "
        "Removal: Clear Linux or Mac System Logs). Same story — covering "
        "tracks — on three different systems."
    ),
)

PRIVILEGE_ESCALATION_VIA_POLICY = Scenario(
    scenario_id="privilege_escalation_via_policy",
    name="Privilege escalation via IAM policy grant",
    technique_ids=(MitreTechniqueId("T1098"), MitreTechniqueId("T1098.001")),
    description=(
        "A non-privileged identity is granted broad administrative permissions "
        "— Account Manipulation, Additional Cloud Credentials sub-technique."
    ),
)

NEW_CREDENTIAL_CREATION = Scenario(
    scenario_id="new_credential_creation",
    name="New credential/account created for persistence",
    technique_ids=(
        MitreTechniqueId("T1136.003"),
        MitreTechniqueId("T1136.001"),
    ),
    description=(
        "A new access key/service account key (Create Account: Cloud "
        "Account) or a new local OS user (Create Account: Local Account) is "
        "created for an identity other than the one making the request — "
        "the persistence mechanism differs by system, the intent doesn't."
    ),
)

BRUTE_FORCE_AUTHENTICATION = Scenario(
    scenario_id="brute_force_authentication",
    name="Repeated failed authentication",
    technique_ids=(MitreTechniqueId("T1110"), MitreTechniqueId("T1110.001")),
    description=(
        "Multiple failed logon attempts against the same account in a short "
        "window — Brute Force, Password Guessing sub-technique. Modeled here "
        "as a single failed-auth event; the *repetition* is what the "
        "Correlation Agent (M26) is meant to notice across several of these, "
        "not something baked into one event."
    ),
)

SUSPICIOUS_PROCESS_EXECUTION = Scenario(
    scenario_id="suspicious_process_execution",
    name="Suspicious process execution",
    technique_ids=(MitreTechniqueId("T1059"), MitreTechniqueId("T1059.001")),
    description=(
        "A living-off-the-land or scripting-interpreter process launched with "
        "an encoded/obfuscated command line — Command and Scripting "
        "Interpreter, PowerShell sub-technique."
    ),
)

C2_COMMUNICATION = Scenario(
    scenario_id="c2_communication",
    name="Command-and-control network communication",
    technique_ids=(
        MitreTechniqueId("T1071"),
        MitreTechniqueId("T1071.004"),
        MitreTechniqueId("T1105"),
    ),
    description=(
        "Outbound network communication (a firewall connection or a DNS "
        "query) to an infrastructure indicator shaped like C2 — Application "
        "Layer Protocol / DNS sub-technique, or Ingress Tool Transfer."
    ),
)
