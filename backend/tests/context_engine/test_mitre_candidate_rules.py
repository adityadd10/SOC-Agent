from __future__ import annotations

from soc_platform.context_engine.domain.mitre_candidate_rules import candidates_for
from soc_platform.events.domain.normalized_event import Severity


class TestMitreCandidateRules:
    def test_failed_authentication_yields_brute_force_candidates(self) -> None:
        result = candidates_for("IAM", "Authentication", "logon_failed", Severity.MEDIUM)
        assert result == ("T1110", "T1110.001")

    def test_successful_informational_authentication_yields_no_candidates(self) -> None:
        # ~96% of real traffic is exactly this shape — must stay quiet.
        result = candidates_for("IAM", "Authentication", "console_login", Severity.INFORMATIONAL)
        assert result == ()

    def test_elevated_severity_successful_authentication_yields_valid_accounts(self) -> None:
        result = candidates_for("IAM", "Authentication", "console_login", Severity.HIGH)
        assert result == ("T1078",)

    def test_account_change_yields_create_account_candidates(self) -> None:
        result = candidates_for("IAM", "Account Change", "create_access_key", Severity.MEDIUM)
        assert result == ("T1136.001", "T1136.003")

    def test_user_access_management_yields_account_manipulation_candidates(self) -> None:
        result = candidates_for(
            "IAM", "User Access Management", "attach_user_policy", Severity.HIGH
        )
        assert result == ("T1098", "T1098.001")

    def test_group_management_yields_account_manipulation_candidates(self) -> None:
        result = candidates_for("IAM", "Group Management", "add_to_group", Severity.HIGH)
        assert result == ("T1098", "T1098.001")

    def test_event_log_activity_always_yields_all_three_log_tampering_candidates(self) -> None:
        # Even at low severity — this OCSF class is only ever assigned to
        # actual log-tampering event types by the M16 mappers, never routine
        # ones, so it doesn't need a severity gate the way process/network do.
        result = candidates_for("System", "Event Log Activity", "stop_logging", Severity.HIGH)
        assert result == ("T1562.008", "T1070.001", "T1070.002")

    def test_low_severity_process_activity_yields_no_candidates(self) -> None:
        result = candidates_for("System", "Process Activity", "process_launched", Severity.LOW)
        assert result == ()

    def test_elevated_severity_process_activity_yields_scripting_candidates(self) -> None:
        result = candidates_for(
            "System", "Process Activity", "process_launched", Severity.CRITICAL
        )
        assert result == ("T1059", "T1059.001")

    def test_elevated_severity_network_activity_yields_c2_candidates(self) -> None:
        for class_name in ("Network Activity", "Tunnel Activity", "DNS Activity"):
            result = candidates_for("Network", class_name, "connection_allowed", Severity.MEDIUM)
            assert result == ("T1071", "T1071.004", "T1105")

    def test_informational_network_activity_yields_no_candidates(self) -> None:
        result = candidates_for(
            "Network", "Network Activity", "connection_allowed", Severity.INFORMATIONAL
        )
        assert result == ()

    def test_unrecognized_class_yields_no_candidates(self) -> None:
        result = candidates_for(
            "Application", "API Activity", "list_buckets", Severity.INFORMATIONAL
        )
        assert result == ()
