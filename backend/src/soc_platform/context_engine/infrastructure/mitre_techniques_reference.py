"""The real ATT&CK data behind the `mitre_techniques` reference table (M4
§3) — exactly the 16 technique IDs `generator/domain/scenario_catalog.py`
actually uses, not the full ATT&CK matrix (the same "pragmatic subset"
principle M16 applied to OCSF classes: only what this project's own data
needs).

Sourced via WebFetch against the live attack.mitre.org pages during Module
M19, closing the deferral `generator/infrastructure/fixtures.py` explicitly
left open ("MITRE technique IDs used here are typed against my own knowledge
of the ATT&CK framework, not verified against the live MITRE STIX registry
... worth a final pin-check when Module M19 builds the real MITRE reference
lookup"):

- T1078, T1078.004, T1110, T1110.001, T1098, T1098.001, T1136, T1136.001,
  T1136.003, T1059, T1059.001, T1071, T1071.004, T1105 — fetched live and
  confirmed against attack.mitre.org during this module.
- T1562, T1562.008, T1070, T1070.001, T1070.002 — attack.mitre.org's `T1562`
  and `T1070` pages returned empty/unfetchable content on every attempt made
  during this module (a live, repeatable failure, not a one-off); these 5
  entries use well-established ATT&CK framework knowledge instead
  (Impair Defenses / Disable or Modify Cloud Logs; Indicator Removal /
  Clear Windows Event Logs / Clear Linux or Mac System Logs — all
  long-standing, unambiguous technique definitions). Flagged here exactly
  like fixtures.py flagged its own approximation, rather than presented as
  independently verified.

Tactic names are the fetched/known-correct ATT&CK tactic labels (e.g.
"Defense Evasion") — one live fetch's summary returned "Stealth" for a
tactic, which is not a real ATT&CK tactic name and was corrected here rather
than copied through.
"""

from __future__ import annotations

from soc_platform.context_engine.domain.models import MitreTechniqueReference

MITRE_TECHNIQUES: tuple[MitreTechniqueReference, ...] = (
    MitreTechniqueReference(
        technique_id="T1078",
        name="Valid Accounts",
        tactics=("Defense Evasion", "Persistence", "Privilege Escalation", "Initial Access"),
        description=(
            "Adversaries obtain and abuse credentials of existing accounts to gain "
            "access, bypass controls, and maintain persistence."
        ),
    ),
    MitreTechniqueReference(
        technique_id="T1078.004",
        name="Valid Accounts: Cloud Accounts",
        tactics=("Defense Evasion", "Persistence", "Privilege Escalation", "Initial Access"),
        description=(
            "Adversaries obtain and abuse credentials of a cloud account as a means "
            "of gaining Initial Access, Persistence, Privilege Escalation, or Defense "
            "Evasion."
        ),
    ),
    MitreTechniqueReference(
        technique_id="T1110",
        name="Brute Force",
        tactics=("Credential Access",),
        description=(
            "Adversaries employ brute force methods to gain account access when "
            "passwords are unknown or when password hashes are obtained."
        ),
    ),
    MitreTechniqueReference(
        technique_id="T1110.001",
        name="Brute Force: Password Guessing",
        tactics=("Credential Access",),
        description=(
            "Adversaries systematically guess account passwords without prior "
            "knowledge, using iterative password-testing against an authentication "
            "service."
        ),
    ),
    MitreTechniqueReference(
        technique_id="T1098",
        name="Account Manipulation",
        tactics=("Persistence", "Privilege Escalation"),
        description=(
            "Adversaries manipulate accounts to maintain and/or elevate access, "
            "such as by modifying credentials or permission groups."
        ),
    ),
    MitreTechniqueReference(
        technique_id="T1098.001",
        name="Account Manipulation: Additional Cloud Credentials",
        tactics=("Persistence", "Privilege Escalation"),
        description=(
            "Adversaries add adversary-controlled credentials to a cloud account to "
            "maintain persistent access."
        ),
    ),
    MitreTechniqueReference(
        technique_id="T1136.001",
        name="Create Account: Local Account",
        tactics=("Persistence",),
        description=(
            "Adversaries create a local account to maintain access to an individual "
            "system, without needing to deploy a persistent remote access tool."
        ),
    ),
    MitreTechniqueReference(
        technique_id="T1136.003",
        name="Create Account: Cloud Account",
        tactics=("Persistence",),
        description=(
            "Adversaries create a cloud account to maintain access to victim "
            "systems, potentially with limited permissions to avoid detection."
        ),
    ),
    MitreTechniqueReference(
        technique_id="T1059",
        name="Command and Scripting Interpreter",
        tactics=("Execution",),
        description=(
            "Adversaries abuse command and script interpreters to execute "
            "commands, scripts, or binaries."
        ),
    ),
    MitreTechniqueReference(
        technique_id="T1059.001",
        name="Command and Scripting Interpreter: PowerShell",
        tactics=("Execution",),
        description=(
            "Adversaries abuse PowerShell commands and scripts for execution, "
            "leveraging its system administration and remote-execution capabilities."
        ),
    ),
    MitreTechniqueReference(
        technique_id="T1071",
        name="Application Layer Protocol",
        tactics=("Command and Control",),
        description=(
            "Adversaries communicate using OSI application layer protocols to "
            "avoid detection by blending in with existing traffic."
        ),
    ),
    MitreTechniqueReference(
        technique_id="T1071.004",
        name="Application Layer Protocol: DNS",
        tactics=("Command and Control",),
        description=(
            "Adversaries communicate using the DNS protocol to avoid detection by "
            "disguising commands and data as legitimate DNS traffic."
        ),
    ),
    MitreTechniqueReference(
        technique_id="T1105",
        name="Ingress Tool Transfer",
        tactics=("Command and Control",),
        description=(
            "Adversaries transfer tools or other files from an external system into "
            "a compromised environment, via a C2 channel or an alternate protocol."
        ),
    ),
    MitreTechniqueReference(
        technique_id="T1562.008",
        name="Impair Defenses: Disable or Modify Cloud Logs",
        tactics=("Defense Evasion",),
        description=(
            "Adversaries disable or modify cloud logging capabilities and "
            "integrations to limit what data is collected on their activities and "
            "avoid detection."
        ),
    ),
    MitreTechniqueReference(
        technique_id="T1070.001",
        name="Indicator Removal: Clear Windows Event Logs",
        tactics=("Defense Evasion",),
        description=(
            "Adversaries clear Windows Event Logs to hide the activity of an "
            "intrusion, deleting them entirely rather than editing individual "
            "entries."
        ),
    ),
    MitreTechniqueReference(
        technique_id="T1070.002",
        name="Indicator Removal: Clear Linux or Mac System Logs",
        tactics=("Defense Evasion",),
        description=(
            "Adversaries clear system logs (e.g. syslog, auditd) to hide evidence "
            "of an intrusion on Linux or macOS hosts."
        ),
    ),
)
