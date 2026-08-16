"""Real per-source generator #3 of 8 (Module M13 — cloud sources, last one).

Shaped like a real GCP Cloud Audit Log entry (protoPayload.methodName/
serviceName/authenticationInfo/requestMetadata, top-level resource/timestamp/
severity/logName) — genuinely different again from AWS's flat eventName shape
and Azure's dual sign-in-log/activity-log shapes. GCP has no CloudTrail-style
"console login" audit event (Cloud Identity sign-in events live in a separate
Admin SDK Reports API, not Cloud Audit Logs), so the "someone is acting as
this identity from somewhere they shouldn't be" signal is represented here as
an anomalous *authenticated API call* (credential/token generation) rather
than a login — which is actually the more accurate way to model it for GCP.
"""

from __future__ import annotations

import random

from soc_platform.events.domain.behavior_class import BehaviorClass
from soc_platform.events.domain.ground_truth import GroundTruth
from soc_platform.events.domain.raw_event import RawEvent
from soc_platform.events.domain.source_type import SourceType
from soc_platform.generator.domain.scenario_catalog import (
    IMPOSSIBLE_TRAVEL_LOGIN,
    LOGGING_DISABLED,
    NEW_CREDENTIAL_CREATION,
    PRIVILEGE_ESCALATION_VIA_POLICY,
)
from soc_platform.generator.infrastructure.fixtures import (
    GCP_PROJECTS,
    IDENTITY_POOL,
    Identity,
    business_hours_timestamp,
    event_id,
    home_ip_for,
    off_hours_timestamp,
    suspicious_ip_for,
)


class GcpAuditGenerator:
    """Implements domain.ports.SourceGenerator for SourceType.GCP_AUDIT."""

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

    def _project(self) -> tuple[str, str]:
        return self._rng.choice(GCP_PROJECTS)

    def _email(self, identity: Identity) -> str:
        return f"{identity.username}@company.iam.gserviceaccount.com"

    def _envelope(
        self,
        identity: Identity,
        method_name: str,
        service_name: str,
        caller_ip: str,
        project_id: str,
        resource_name: str,
        resource_type: str = "project",
        status_code: int = 0,
        log_type: str = "activity",
        timestamp=None,
    ) -> dict:
        ts = timestamp or business_hours_timestamp(self._rng)
        return {
            "protoPayload": {
                "@type": "type.googleapis.com/google.cloud.audit.AuditLog",
                "authenticationInfo": {"principalEmail": self._email(identity)},
                "requestMetadata": {
                    "callerIp": caller_ip,
                    "callerSuppliedUserAgent": "google-cloud-sdk gcloud/470.0.0",
                },
                "serviceName": service_name,
                "methodName": method_name,
                "resourceName": resource_name,
                "status": {"code": status_code},
            },
            "insertId": event_id(self._rng),
            "resource": {"type": resource_type, "labels": {"project_id": project_id}},
            "timestamp": ts.isoformat(),
            "severity": "NOTICE" if status_code == 0 else "WARNING",
            "logName": f"projects/{project_id}/logs/cloudaudit.googleapis.com%2F{log_type}",
        }

    # --- normal -------------------------------------------------------

    def _normal(self) -> RawEvent:
        identity = self._identity()
        project_id, environment = self._project()
        template = self._rng.choice(["storage_get", "compute_list", "bigquery_job"])

        if template == "storage_get":
            payload = self._envelope(
                identity,
                method_name="storage.objects.get",
                service_name="storage.googleapis.com",
                caller_ip=home_ip_for(identity, self._rng),
                project_id=project_id,
                resource_name=f"projects/_/buckets/{environment}-app-data/objects/report.csv",
                resource_type="gcs_bucket",
            )
        elif template == "compute_list":
            payload = self._envelope(
                identity,
                method_name="compute.instances.list",
                service_name="compute.googleapis.com",
                caller_ip=home_ip_for(identity, self._rng),
                project_id=project_id,
                resource_name=f"projects/{project_id}/zones/us-central1-a/instances",
                resource_type="gce_instance",
            )
        else:
            payload = self._envelope(
                identity,
                method_name="google.cloud.bigquery.v2.JobService.InsertJob",
                service_name="bigquery.googleapis.com",
                caller_ip=home_ip_for(identity, self._rng),
                project_id=project_id,
                resource_name=f"projects/{project_id}/jobs/job_{self._rng.randint(1000, 9999)}",
                resource_type="bigquery_resource",
            )

        return RawEvent(
            source_type=SourceType.GCP_AUDIT,
            raw_payload=payload,
            ground_truth=GroundTruth(is_malicious=False, behavior_class=BehaviorClass.NORMAL),
            partition_key=identity.user_id,
        )

    # --- suspicious -------------------------------------------------------

    def _suspicious(self) -> RawEvent:
        identity = self._identity()
        project_id, _ = self._project()
        template = self._rng.choice(["off_hours_call", "permission_denied"])

        if template == "off_hours_call":
            payload = self._envelope(
                identity,
                method_name="compute.instances.list",
                service_name="compute.googleapis.com",
                caller_ip=home_ip_for(identity, self._rng),
                project_id=project_id,
                resource_name=f"projects/{project_id}/zones/us-central1-a/instances",
                resource_type="gce_instance",
                timestamp=off_hours_timestamp(self._rng),
            )
        else:
            payload = self._envelope(
                identity,
                method_name="storage.objects.get",
                service_name="storage.googleapis.com",
                caller_ip=home_ip_for(identity, self._rng),
                project_id=project_id,
                resource_name="projects/_/buckets/prod-secrets/objects/config.json",
                resource_type="gcs_bucket",
                status_code=7,  # PERMISSION_DENIED
            )

        return RawEvent(
            source_type=SourceType.GCP_AUDIT,
            raw_payload=payload,
            ground_truth=GroundTruth(is_malicious=False, behavior_class=BehaviorClass.SUSPICIOUS),
            partition_key=identity.user_id,
        )

    # --- malicious --------------------------------------------------------

    def _malicious(self) -> RawEvent:
        identity = self._identity()
        project_id, _ = self._project()
        scenario = self._rng.choice(
            [
                IMPOSSIBLE_TRAVEL_LOGIN,
                LOGGING_DISABLED,
                PRIVILEGE_ESCALATION_VIA_POLICY,
                NEW_CREDENTIAL_CREATION,
            ]
        )
        suspicious_ip = suspicious_ip_for(identity, self._rng)

        if scenario is IMPOSSIBLE_TRAVEL_LOGIN:
            # No login concept in GCP audit logs — modeled as a token/credential
            # generation call from an anomalous location instead (see module docstring).
            payload = self._envelope(
                identity,
                method_name="google.iam.credentials.v1.GenerateAccessToken",
                service_name="iamcredentials.googleapis.com",
                caller_ip=suspicious_ip,
                project_id=project_id,
                resource_name=f"projects/-/serviceAccounts/{self._email(identity)}",
                resource_type="service_account",
                timestamp=off_hours_timestamp(self._rng),
            )
            technique = scenario.technique_ids[1].id  # T1078.004

        elif scenario is LOGGING_DISABLED:
            payload = self._envelope(
                identity,
                method_name="google.logging.v2.ConfigServiceV2.DeleteSink",
                service_name="logging.googleapis.com",
                caller_ip=suspicious_ip,
                project_id=project_id,
                resource_name=f"projects/{project_id}/sinks/central-siem-export",
                resource_type="logging_sink",
                timestamp=off_hours_timestamp(self._rng),
            )
            technique = scenario.technique_ids[0].id

        elif scenario is PRIVILEGE_ESCALATION_VIA_POLICY:
            target = self._rng.choice([i for i in IDENTITY_POOL if not i.is_privileged])
            payload = self._envelope(
                identity,
                method_name="SetIamPolicy",
                service_name="cloudresourcemanager.googleapis.com",
                caller_ip=suspicious_ip,
                project_id=project_id,
                resource_name=f"projects/{project_id}",
                resource_type="project",
                timestamp=off_hours_timestamp(self._rng),
            )
            payload["protoPayload"]["serviceData"] = {
                "policyDelta": {
                    "bindingDeltas": [
                        {
                            "action": "ADD",
                            "role": "roles/owner",
                            "member": f"user:{self._email(target)}",
                        }
                    ]
                }
            }
            technique = scenario.technique_ids[1].id  # T1098.001

        else:  # NEW_CREDENTIAL_CREATION
            target = self._rng.choice([i for i in IDENTITY_POOL if i.user_id != identity.user_id])
            payload = self._envelope(
                identity,
                method_name="google.iam.admin.v1.CreateServiceAccountKey",
                service_name="iam.googleapis.com",
                caller_ip=suspicious_ip,
                project_id=project_id,
                resource_name=f"projects/-/serviceAccounts/{self._email(target)}/keys/{event_id(self._rng)[:16]}",
                resource_type="service_account_key",
                timestamp=off_hours_timestamp(self._rng),
            )
            technique = scenario.technique_ids[0].id

        return RawEvent(
            source_type=SourceType.GCP_AUDIT,
            raw_payload=payload,
            ground_truth=GroundTruth(
                is_malicious=True,
                behavior_class=BehaviorClass.MALICIOUS,
                attack_technique=technique,
                scenario_id=scenario.scenario_id,
            ),
            partition_key=identity.user_id,
        )
