"""Real per-source generator #5 of 8 (Module M14 — host/network sources).

Shaped like a parsed syslog record — the fields a real rsyslog/journald
forwarder would actually emit (timestamp, host, process/tag, pid, message,
facility, severity), not a bare unstructured text line, since that's what
Module M16's mapper will actually receive from a collector in practice.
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
    NORMAL_LINUX_COMMANDS,
    SERVERS,
    SUSPICIOUS_LINUX_COMMANDS,
    Identity,
    business_hours_timestamp,
    home_ip_for,
    off_hours_timestamp,
    suspicious_ip_for,
)


class LinuxSyslogGenerator:
    """Implements domain.ports.SourceGenerator for SourceType.LINUX_SYSLOG."""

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

    def _server(self) -> str:
        return self._rng.choice(SERVERS)

    def _envelope(
        self,
        host: str,
        process: str,
        message: str,
        facility: str = "auth",
        severity: str = "info",
        timestamp=None,
    ) -> dict:
        ts = timestamp or business_hours_timestamp(self._rng)
        return {
            "timestamp": ts.isoformat(),
            "host": host,
            "process": process,
            "pid": self._rng.randint(1000, 65000),
            "message": message,
            "facility": facility,
            "severity": severity,
        }

    # --- normal ---------------------------------------------------------

    def _normal(self) -> RawEvent:
        identity = self._identity()
        host = self._server()
        template = self._rng.choice(["ssh_logon", "sudo_command", "cron_job"])

        if template == "ssh_logon":
            ip = home_ip_for(identity, self._rng)
            payload = self._envelope(
                host,
                "sshd",
                f"Accepted publickey for {identity.username} from {ip} port "
                f"{self._rng.randint(20000, 60000)} ssh2",
            )
        elif template == "sudo_command":
            process_name, command_line = self._rng.choice(NORMAL_LINUX_COMMANDS)
            payload = self._envelope(
                host,
                "sudo",
                f"{identity.username} : TTY=pts/0 ; PWD=/home/{identity.username} ; "
                f"USER=root ; COMMAND={command_line}",
            )
        else:
            payload = self._envelope(
                host, "CRON", "(root) CMD (/usr/bin/backup.sh)", facility="cron"
            )

        return RawEvent(
            source_type=SourceType.LINUX_SYSLOG,
            raw_payload=payload,
            ground_truth=GroundTruth(is_malicious=False, behavior_class=BehaviorClass.NORMAL),
            partition_key=identity.user_id,
        )

    # --- suspicious -------------------------------------------------------

    def _suspicious(self) -> RawEvent:
        identity = self._identity()
        host = self._server()
        template = self._rng.choice(["ssh_failure", "off_hours_sudo"])

        if template == "ssh_failure":
            ip = home_ip_for(identity, self._rng)
            payload = self._envelope(
                host,
                "sshd",
                f"Failed password for {identity.username} from {ip} port "
                f"{self._rng.randint(20000, 60000)} ssh2",
                severity="warning",
            )
        else:
            process_name, command_line = self._rng.choice(NORMAL_LINUX_COMMANDS)
            payload = self._envelope(
                host,
                "sudo",
                f"{identity.username} : TTY=pts/1 ; PWD=/home/{identity.username} ; "
                f"USER=root ; COMMAND={command_line}",
                timestamp=off_hours_timestamp(self._rng),
            )

        return RawEvent(
            source_type=SourceType.LINUX_SYSLOG,
            raw_payload=payload,
            ground_truth=GroundTruth(is_malicious=False, behavior_class=BehaviorClass.SUSPICIOUS),
            partition_key=identity.user_id,
        )

    # --- malicious --------------------------------------------------------

    def _malicious(self) -> RawEvent:
        identity = self._identity()
        host = self._server()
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
            ip = suspicious_ip_for(identity, self._rng)
            payload = self._envelope(
                host,
                "sshd",
                f"Failed password for {identity.username} from {ip} port "
                f"{self._rng.randint(20000, 60000)} ssh2",
                severity="warning",
                timestamp=ts,
            )
            technique = scenario.technique_ids[1].id  # T1110.001

        elif scenario is LOGGING_DISABLED:
            payload = self._envelope(
                host,
                "sudo",
                f"{identity.username} : TTY=pts/0 ; PWD=/root ; USER=root ; "
                f"COMMAND=/bin/systemctl stop rsyslog",
                timestamp=ts,
            )
            technique = scenario.technique_ids[2].id  # T1070.002

        elif scenario is SUSPICIOUS_PROCESS_EXECUTION:
            process_name, command_line = self._rng.choice(SUSPICIOUS_LINUX_COMMANDS)
            payload = self._envelope(
                host,
                process_name,
                command_line,
                facility="daemon",
                severity="warning",
                timestamp=ts,
            )
            technique = scenario.technique_ids[1].id  # T1059.001 (closest catalog entry)

        elif scenario is PRIVILEGE_ESCALATION_VIA_POLICY:
            target = self._rng.choice([i for i in IDENTITY_POOL if not i.is_privileged])
            payload = self._envelope(
                host,
                "sudo",
                f"{identity.username} : TTY=pts/0 ; PWD=/root ; USER=root ; "
                f"COMMAND=/usr/sbin/usermod -aG sudo {target.username}",
                timestamp=ts,
            )
            technique = scenario.technique_ids[0].id  # T1098

        else:  # NEW_CREDENTIAL_CREATION
            new_username = f"svc-{self._rng.randint(1000, 9999)}"
            payload = self._envelope(
                host,
                "useradd",
                f"new user: name={new_username}, UID=1099, GID=1099, home=/home/{new_username}",
                timestamp=ts,
            )
            technique = scenario.technique_ids[1].id  # T1136.001

        return RawEvent(
            source_type=SourceType.LINUX_SYSLOG,
            raw_payload=payload,
            ground_truth=GroundTruth(
                is_malicious=True,
                behavior_class=BehaviorClass.MALICIOUS,
                attack_technique=technique,
                scenario_id=scenario.scenario_id,
            ),
            partition_key=identity.user_id,
        )
