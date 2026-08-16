"""Real per-source generator #2 of 8 (Module M13 — cloud sources).

Azure actually has two distinct log schemas that both matter here: the
Azure AD **sign-in log** (userPrincipalName, ipAddress, status.errorCode,
riskState, ...) for authentication events, and the **Activity Log**
(operationName, category, caller, callerIpAddress, ...) for resource/
management-plane operations. Modeling both, not flattening them into one
shape, because that's genuinely how Azure emits them and Module M16's OCSF
mapper needs the real distinction to map each correctly.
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
    AZURE_SUBSCRIPTIONS,
    IDENTITY_POOL,
    Identity,
    business_hours_timestamp,
    event_id,
    home_ip_for,
    off_hours_timestamp,
    suspicious_ip_and_country_for,
)

_COUNTRY_CITY = {
    "US": "New York",
    "IE": "Dublin",
    "FR": "Paris",
    "JP": "Tokyo",
    "DE": "Berlin",
    "BR": "Sao Paulo",
    "RU": "Moscow",
    "KP": "Pyongyang",
    "IR": "Tehran",
    "RO": "Bucharest",
    "VN": "Hanoi",
}


class AzureActivityGenerator:
    """Implements domain.ports.SourceGenerator for SourceType.AZURE_ACTIVITY."""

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

    def _subscription(self) -> tuple[str, str]:
        return self._rng.choice(AZURE_SUBSCRIPTIONS)

    def _upn(self, identity: Identity) -> str:
        return f"{identity.username}@company.onmicrosoft.com"

    def _signin_envelope(
        self,
        identity: Identity,
        ip: str,
        country: str,
        success: bool,
        risk_state: str = "none",
        timestamp=None,
    ) -> dict:
        ts = timestamp or business_hours_timestamp(self._rng)
        return {
            "id": event_id(self._rng),
            "createdDateTime": ts.isoformat(),
            "userDisplayName": identity.username,
            "userPrincipalName": self._upn(identity),
            "userId": identity.user_id,
            "appId": "797f4846-ba00-4fd7-ba43-dac1f8f63013",
            "appDisplayName": "Azure Portal",
            "ipAddress": ip,
            "clientAppUsed": "Browser",
            "correlationId": event_id(self._rng),
            "isInteractive": True,
            "riskState": risk_state,
            "status": {
                "errorCode": 0 if success else 50126,
                "failureReason": None if success else "Invalid username or password",
            },
            "location": {
                "city": _COUNTRY_CITY.get(country, "Unknown"),
                "countryOrRegion": country,
            },
        }

    def _activity_envelope(
        self,
        identity: Identity,
        operation_name: str,
        category: str,
        caller_ip: str,
        subscription_id: str,
        status: str = "Succeeded",
        properties: dict | None = None,
        timestamp=None,
    ) -> dict:
        ts = timestamp or business_hours_timestamp(self._rng)
        return {
            "eventTimestamp": ts.isoformat(),
            "operationName": {"value": operation_name, "localizedValue": operation_name},
            "category": {"value": category, "localizedValue": category},
            "level": "Informational",
            "subscriptionId": subscription_id,
            "caller": self._upn(identity),
            "correlationId": event_id(self._rng),
            "callerIpAddress": caller_ip,
            "status": {"value": status},
            "properties": properties or {},
        }

    # --- normal -------------------------------------------------------

    def _normal(self) -> RawEvent:
        identity = self._identity()
        subscription_id, environment = self._subscription()
        template = self._rng.choice(["sign_in", "resource_write", "storage_read"])

        if template == "sign_in":
            payload = self._signin_envelope(
                identity,
                ip=home_ip_for(identity, self._rng),
                country=identity.home_country,
                success=True,
            )
        elif template == "resource_write":
            payload = self._activity_envelope(
                identity,
                operation_name="Microsoft.Compute/virtualMachines/restart/action",
                category="Administrative",
                caller_ip=home_ip_for(identity, self._rng),
                subscription_id=subscription_id,
                properties={"resource": f"{environment}-vm-{self._rng.randint(1, 20):02d}"},
            )
        else:
            payload = self._activity_envelope(
                identity,
                operation_name="Microsoft.Storage/storageAccounts/blobServices/containers/read",
                category="Administrative",
                caller_ip=home_ip_for(identity, self._rng),
                subscription_id=subscription_id,
                properties={"container": f"{environment}-app-data"},
            )

        return RawEvent(
            source_type=SourceType.AZURE_ACTIVITY,
            raw_payload=payload,
            ground_truth=GroundTruth(is_malicious=False, behavior_class=BehaviorClass.NORMAL),
            partition_key=identity.user_id,
        )

    # --- suspicious -----------------------------------------------------

    def _suspicious(self) -> RawEvent:
        identity = self._identity()
        template = self._rng.choice(["off_hours_signin", "signin_failure"])

        if template == "off_hours_signin":
            payload = self._signin_envelope(
                identity,
                ip=home_ip_for(identity, self._rng),
                country=identity.home_country,
                success=True,
                timestamp=off_hours_timestamp(self._rng),
            )
        else:
            payload = self._signin_envelope(
                identity,
                ip=home_ip_for(identity, self._rng),
                country=identity.home_country,
                success=False,
            )

        return RawEvent(
            source_type=SourceType.AZURE_ACTIVITY,
            raw_payload=payload,
            ground_truth=GroundTruth(is_malicious=False, behavior_class=BehaviorClass.SUSPICIOUS),
            partition_key=identity.user_id,
        )

    # --- malicious --------------------------------------------------------

    def _malicious(self) -> RawEvent:
        identity = self._identity()
        subscription_id, _ = self._subscription()
        scenario = self._rng.choice(
            [
                IMPOSSIBLE_TRAVEL_LOGIN,
                LOGGING_DISABLED,
                PRIVILEGE_ESCALATION_VIA_POLICY,
                NEW_CREDENTIAL_CREATION,
            ]
        )
        suspicious_ip, suspicious_country = suspicious_ip_and_country_for(identity, self._rng)

        if scenario is IMPOSSIBLE_TRAVEL_LOGIN:
            payload = self._signin_envelope(
                identity,
                ip=suspicious_ip,
                country=suspicious_country,
                success=True,
                risk_state="atRisk",
                timestamp=off_hours_timestamp(self._rng),
            )
            technique = scenario.technique_ids[1].id  # T1078.004

        elif scenario is LOGGING_DISABLED:
            payload = self._activity_envelope(
                identity,
                operation_name="Microsoft.Insights/diagnosticSettings/delete",
                category="Administrative",
                caller_ip=suspicious_ip,
                subscription_id=subscription_id,
                properties={"settingName": "central-siem-forwarding"},
                timestamp=off_hours_timestamp(self._rng),
            )
            technique = scenario.technique_ids[0].id

        elif scenario is PRIVILEGE_ESCALATION_VIA_POLICY:
            target = self._rng.choice([i for i in IDENTITY_POOL if not i.is_privileged])
            payload = self._activity_envelope(
                identity,
                operation_name="Microsoft.Authorization/roleAssignments/write",
                category="Administrative",
                caller_ip=suspicious_ip,
                subscription_id=subscription_id,
                properties={"principal": self._upn(target), "roleDefinitionName": "Owner"},
                timestamp=off_hours_timestamp(self._rng),
            )
            technique = scenario.technique_ids[1].id  # T1098.001

        else:  # NEW_CREDENTIAL_CREATION
            target = self._rng.choice([i for i in IDENTITY_POOL if i.user_id != identity.user_id])
            payload = self._activity_envelope(
                identity,
                operation_name="Microsoft.Graph/applications/credentials/write",
                category="Administrative",
                caller_ip=suspicious_ip,
                subscription_id=subscription_id,
                properties={"targetApplicationOwner": self._upn(target)},
                timestamp=off_hours_timestamp(self._rng),
            )
            technique = scenario.technique_ids[0].id

        return RawEvent(
            source_type=SourceType.AZURE_ACTIVITY,
            raw_payload=payload,
            ground_truth=GroundTruth(
                is_malicious=True,
                behavior_class=BehaviorClass.MALICIOUS,
                attack_technique=technique,
                scenario_id=scenario.scenario_id,
            ),
            partition_key=identity.user_id,
        )
