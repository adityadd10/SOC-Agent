"""Real per-source generator #4 of 8 (Module M14 — host/network sources).

Shaped like a real Windows Security Event Log entry — EventID-keyed (4624
logon success, 4625 logon failure, 4688 process creation, 4672 special
privileges assigned, 1102 audit log cleared, 4720 user created, 4732 added to
security group), EventData carrying the SID/username/logon-type fields an
actual Windows Event Forwarding pipeline would emit. Module M16's OCSF mapper
keys off EventID exactly as docs/architecture/03-event-schemas.md §3 says.
"""

from __future__ import annotations

import random

from soc_platform.events.domain.behavior_class import BehaviorClass
from soc_platform.events.domain.ground_truth import GroundTruth
from soc_platform.events.domain.raw_event import RawEvent
from soc_platform.events.domain.source_type import SourceType
from soc_platform.generator.domain.scenario_catalog import (
    BRUTE_FORCE_AUTHENTICATION,
    LOGGING_DISABLED,
    NEW_CREDENTIAL_CREATION,
    PRIVILEGE_ESCALATION_VIA_POLICY,
    SUSPICIOUS_PROCESS_EXECUTION,
)
from soc_platform.generator.infrastructure.fixtures import (
    IDENTITY_POOL,
    NORMAL_PROCESSES,
    SUSPICIOUS_PROCESSES,
    Identity,
    business_hours_timestamp,
    event_id,
    hostname_for,
    off_hours_timestamp,
    windows_sid_for,
)


class WindowsEventGenerator:
    """Implements domain.ports.SourceGenerator for SourceType.WINDOWS_EVENT."""

    def __init__(self, seed: int | None = None) -> None:
        self._rng = random.Random(seed)

    def generate(self, behavior_class: BehaviorClass) -> RawEvent:
        if behavior_class == BehaviorClass.NORMAL:
            return self._normal()
        if behavior_class == BehaviorClass.SUSPICIOUS:
            return self._suspicious()
        return self._malicious()

    # --- shared helpers -----------------------------------------------

    def _identity(self) -> Identity:
        return self._rng.choice(IDENTITY_POOL)

    def _envelope(
        self, identity: Identity, event_id_num: int, event_data: dict, timestamp=None
    ) -> dict:
        ts = timestamp or business_hours_timestamp(self._rng)
        return {
            "EventID": event_id_num,
            "TimeCreated": ts.isoformat(),
            "Computer": hostname_for(identity),
            "Channel": "Security",
            "EventRecordID": event_id(self._rng)[:10],
            "EventData": event_data,
        }

    def _logon_event_data(self, identity: Identity, logon_type: int) -> dict:
        return {
            "SubjectUserSid": "S-1-5-18",
            "SubjectUserName": f"{hostname_for(identity).split('.')[0]}$",
            "SubjectDomainName": "CORP",
            "TargetUserSid": windows_sid_for(identity),
            "TargetUserName": identity.username,
            "TargetDomainName": "CORP",
            "LogonType": logon_type,
            "LogonProcessName": "User32",
            "WorkstationName": hostname_for(identity).split(".")[0],
        }

    # --- normal ---------------------------------------------------------

    def _normal(self) -> RawEvent:
        identity = self._identity()
        template = self._rng.choice(["logon_success", "process_create", "privileged_logon"])

        if template == "logon_success":
            payload = self._envelope(identity, 4624, self._logon_event_data(identity, logon_type=2))
        elif template == "process_create":
            process_name, command_line = self._rng.choice(NORMAL_PROCESSES)
            payload = self._envelope(
                identity,
                4688,
                {
                    "SubjectUserName": identity.username,
                    "SubjectDomainName": "CORP",
                    "NewProcessName": rf"C:\Windows\System32\{process_name}",
                    "CommandLine": command_line,
                    "ParentProcessName": r"C:\Windows\explorer.exe",
                },
            )
        else:
            payload = self._envelope(
                identity,
                4672,
                {
                    "SubjectUserSid": windows_sid_for(identity),
                    "SubjectUserName": identity.username,
                    "SubjectDomainName": "CORP",
                    "PrivilegeList": "SeBackupPrivilege\n\t\tSeSecurityPrivilege",
                },
            )

        return RawEvent(
            source_type=SourceType.WINDOWS_EVENT,
            raw_payload=payload,
            ground_truth=GroundTruth(is_malicious=False, behavior_class=BehaviorClass.NORMAL),
            partition_key=identity.user_id,
        )

    # --- suspicious -------------------------------------------------------

    def _suspicious(self) -> RawEvent:
        identity = self._identity()
        template = self._rng.choice(["logon_failure", "off_hours_process"])

        if template == "logon_failure":
            data = self._logon_event_data(identity, logon_type=2)
            data["Status"] = "0xC000006D"
            data["FailureReason"] = "Unknown user name or bad password"
            payload = self._envelope(identity, 4625, data)
        else:
            process_name, command_line = self._rng.choice(NORMAL_PROCESSES)
            payload = self._envelope(
                identity,
                4688,
                {
                    "SubjectUserName": identity.username,
                    "SubjectDomainName": "CORP",
                    "NewProcessName": rf"C:\Windows\System32\{process_name}",
                    "CommandLine": command_line,
                    "ParentProcessName": r"C:\Windows\explorer.exe",
                },
                timestamp=off_hours_timestamp(self._rng),
            )

        return RawEvent(
            source_type=SourceType.WINDOWS_EVENT,
            raw_payload=payload,
            ground_truth=GroundTruth(is_malicious=False, behavior_class=BehaviorClass.SUSPICIOUS),
            partition_key=identity.user_id,
        )

    # --- malicious --------------------------------------------------------

    def _malicious(self) -> RawEvent:
        identity = self._identity()
        scenario = self._rng.choice(
            [
                BRUTE_FORCE_AUTHENTICATION,
                LOGGING_DISABLED,
                SUSPICIOUS_PROCESS_EXECUTION,
                PRIVILEGE_ESCALATION_VIA_POLICY,
                NEW_CREDENTIAL_CREATION,
            ]
        )
        ts = off_hours_timestamp(self._rng)

        if scenario is BRUTE_FORCE_AUTHENTICATION:
            data = self._logon_event_data(identity, logon_type=3)
            data["Status"] = "0xC000006A"
            data["FailureReason"] = "Unknown user name or bad password"
            payload = self._envelope(identity, 4625, data, timestamp=ts)
            technique = scenario.technique_ids[1].id  # T1110.001

        elif scenario is LOGGING_DISABLED:
            payload = self._envelope(
                identity,
                1102,
                {
                    "SubjectUserSid": windows_sid_for(identity),
                    "SubjectUserName": identity.username,
                    "SubjectDomainName": "CORP",
                },
                timestamp=ts,
            )
            technique = scenario.technique_ids[1].id  # T1070.001

        elif scenario is SUSPICIOUS_PROCESS_EXECUTION:
            process_name, command_line = self._rng.choice(SUSPICIOUS_PROCESSES)
            payload = self._envelope(
                identity,
                4688,
                {
                    "SubjectUserName": identity.username,
                    "SubjectDomainName": "CORP",
                    "NewProcessName": rf"C:\Windows\System32\{process_name}",
                    "CommandLine": command_line,
                    "ParentProcessName": r"C:\Windows\explorer.exe",
                },
                timestamp=ts,
            )
            technique = scenario.technique_ids[1].id  # T1059.001

        elif scenario is PRIVILEGE_ESCALATION_VIA_POLICY:
            target = self._rng.choice([i for i in IDENTITY_POOL if not i.is_privileged])
            payload = self._envelope(
                identity,
                4732,
                {
                    "SubjectUserSid": windows_sid_for(identity),
                    "SubjectUserName": identity.username,
                    "SubjectDomainName": "CORP",
                    "MemberSid": windows_sid_for(target),
                    "MemberName": target.username,
                    "TargetUserName": "Administrators",
                },
                timestamp=ts,
            )
            technique = scenario.technique_ids[0].id  # T1098

        else:  # NEW_CREDENTIAL_CREATION
            new_username = f"svc-{self._rng.randint(1000, 9999)}"
            payload = self._envelope(
                identity,
                4720,
                {
                    "SubjectUserSid": windows_sid_for(identity),
                    "SubjectUserName": identity.username,
                    "SubjectDomainName": "CORP",
                    "TargetUserName": new_username,
                    "TargetDomainName": "CORP",
                },
                timestamp=ts,
            )
            technique = scenario.technique_ids[0].id  # T1136.003

        return RawEvent(
            source_type=SourceType.WINDOWS_EVENT,
            raw_payload=payload,
            ground_truth=GroundTruth(
                is_malicious=True,
                behavior_class=BehaviorClass.MALICIOUS,
                attack_technique=technique,
                scenario_id=scenario.scenario_id,
            ),
            partition_key=identity.user_id,
        )
