"""Real per-source generator #1 of 8 (Module M13 — cloud sources).

Produces payloads shaped like actual AWS CloudTrail records (field names:
eventVersion, userIdentity, eventTime, eventSource, eventName, awsRegion,
sourceIPAddress, requestParameters, responseElements, ...) — this is what
Module M16's OCSF mapper will need real fields to map from, so the shape
matters, not just "some JSON."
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
    AWS_ACCOUNTS,
    IDENTITY_POOL,
    Identity,
    business_hours_timestamp,
    event_id,
    home_ip_for,
    off_hours_timestamp,
    suspicious_ip_for,
)


class AwsCloudTrailGenerator:
    """Implements domain.ports.SourceGenerator for SourceType.AWS_CLOUDTRAIL."""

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

    def _account(self) -> tuple[str, str]:
        return self._rng.choice(AWS_ACCOUNTS)

    def _envelope(
        self,
        identity: Identity,
        event_name: str,
        event_source: str,
        source_ip: str,
        aws_region: str,
        account_id: str,
        request_parameters: dict | None = None,
        response_elements: dict | None = None,
        additional_event_data: dict | None = None,
        event_type: str = "AwsApiCall",
        timestamp=None,
        user_agent: str = "aws-cli/2.15.0 Python/3.12",
    ) -> dict:
        ts = timestamp or business_hours_timestamp(self._rng)
        return {
            "eventVersion": "1.08",
            "userIdentity": {
                "type": "IAMUser",
                "principalId": identity.user_id,
                "arn": f"arn:aws:iam::{account_id}:user/{identity.username}",
                "accountId": account_id,
                "userName": identity.username,
            },
            "eventTime": ts.isoformat(),
            "eventSource": event_source,
            "eventName": event_name,
            "awsRegion": aws_region,
            "sourceIPAddress": source_ip,
            "userAgent": user_agent,
            "requestParameters": request_parameters,
            "responseElements": response_elements,
            "additionalEventData": additional_event_data,
            "eventID": event_id(self._rng),
            "eventType": event_type,
            "recipientAccountId": account_id,
        }

    # --- normal ---------------------------------------------------------

    def _normal(self) -> RawEvent:
        identity = self._identity()
        account_id, environment = self._account()
        template = self._rng.choice(["console_login", "s3_get_object", "ec2_describe"])

        if template == "console_login":
            payload = self._envelope(
                identity,
                event_name="ConsoleLogin",
                event_source="signin.amazonaws.com",
                source_ip=home_ip_for(identity, self._rng),
                aws_region=identity.home_region,
                account_id=account_id,
                response_elements={"ConsoleLogin": "Success"},
                additional_event_data={"MFAUsed": "Yes"},
                event_type="AwsConsoleSignIn",
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
            )
        elif template == "s3_get_object":
            payload = self._envelope(
                identity,
                event_name="GetObject",
                event_source="s3.amazonaws.com",
                source_ip=home_ip_for(identity, self._rng),
                aws_region=identity.home_region,
                account_id=account_id,
                request_parameters={
                    "bucketName": f"{environment}-app-data",
                    "key": f"reports/{self._rng.randint(1000, 9999)}.csv",
                },
            )
        else:
            payload = self._envelope(
                identity,
                event_name="DescribeInstances",
                event_source="ec2.amazonaws.com",
                source_ip=home_ip_for(identity, self._rng),
                aws_region=identity.home_region,
                account_id=account_id,
                request_parameters={"instancesSet": {}},
            )

        return RawEvent(
            source_type=SourceType.AWS_CLOUDTRAIL,
            raw_payload=payload,
            ground_truth=GroundTruth(is_malicious=False, behavior_class=BehaviorClass.NORMAL),
            partition_key=identity.user_id,
        )

    # --- suspicious -------------------------------------------------------

    def _suspicious(self) -> RawEvent:
        identity = self._identity()
        account_id, _ = self._account()
        template = self._rng.choice(["off_hours_login", "login_failure"])

        if template == "off_hours_login":
            payload = self._envelope(
                identity,
                event_name="ConsoleLogin",
                event_source="signin.amazonaws.com",
                source_ip=home_ip_for(identity, self._rng),
                aws_region=identity.home_region,
                account_id=account_id,
                response_elements={"ConsoleLogin": "Success"},
                additional_event_data={"MFAUsed": "Yes"},
                event_type="AwsConsoleSignIn",
                timestamp=off_hours_timestamp(self._rng),
            )
        else:
            payload = self._envelope(
                identity,
                event_name="ConsoleLogin",
                event_source="signin.amazonaws.com",
                source_ip=home_ip_for(identity, self._rng),
                aws_region=identity.home_region,
                account_id=account_id,
                response_elements={"ConsoleLogin": "Failure"},
                additional_event_data={"MFAUsed": "No", "LoginTo": "AWS Console"},
                event_type="AwsConsoleSignIn",
            )

        return RawEvent(
            source_type=SourceType.AWS_CLOUDTRAIL,
            raw_payload=payload,
            ground_truth=GroundTruth(is_malicious=False, behavior_class=BehaviorClass.SUSPICIOUS),
            partition_key=identity.user_id,
        )

    # --- malicious --------------------------------------------------------

    def _malicious(self) -> RawEvent:
        identity = self._identity()
        account_id, _ = self._account()
        scenario = self._rng.choice(
            [
                IMPOSSIBLE_TRAVEL_LOGIN,
                LOGGING_DISABLED,
                PRIVILEGE_ESCALATION_VIA_POLICY,
                NEW_CREDENTIAL_CREATION,
            ]
        )

        if scenario is IMPOSSIBLE_TRAVEL_LOGIN:
            payload = self._envelope(
                identity,
                event_name="ConsoleLogin",
                event_source="signin.amazonaws.com",
                source_ip=suspicious_ip_for(identity, self._rng),
                aws_region=identity.home_region,
                account_id=account_id,
                response_elements={"ConsoleLogin": "Success"},
                additional_event_data={"MFAUsed": "No"},
                event_type="AwsConsoleSignIn",
                timestamp=off_hours_timestamp(self._rng),
            )
            technique = scenario.technique_ids[1].id  # T1078.004

        elif scenario is LOGGING_DISABLED:
            event_name = self._rng.choice(["StopLogging", "DeleteTrail"])
            payload = self._envelope(
                identity,
                event_name=event_name,
                event_source="cloudtrail.amazonaws.com",
                source_ip=suspicious_ip_for(identity, self._rng),
                aws_region=identity.home_region,
                account_id=account_id,
                request_parameters={"name": f"{account_id}-org-trail"},
                timestamp=off_hours_timestamp(self._rng),
            )
            technique = scenario.technique_ids[0].id

        elif scenario is PRIVILEGE_ESCALATION_VIA_POLICY:
            target = self._rng.choice([i for i in IDENTITY_POOL if not i.is_privileged])
            payload = self._envelope(
                identity,
                event_name="AttachUserPolicy",
                event_source="iam.amazonaws.com",
                source_ip=suspicious_ip_for(identity, self._rng),
                aws_region=identity.home_region,
                account_id=account_id,
                request_parameters={
                    "userName": target.username,
                    "policyArn": "arn:aws:iam::aws:policy/AdministratorAccess",
                },
                timestamp=off_hours_timestamp(self._rng),
            )
            technique = scenario.technique_ids[1].id  # T1098.001

        else:  # NEW_CREDENTIAL_CREATION
            target = self._rng.choice([i for i in IDENTITY_POOL if i.user_id != identity.user_id])
            payload = self._envelope(
                identity,
                event_name="CreateAccessKey",
                event_source="iam.amazonaws.com",
                source_ip=suspicious_ip_for(identity, self._rng),
                aws_region=identity.home_region,
                account_id=account_id,
                request_parameters={"userName": target.username},
                response_elements={"accessKey": {"userName": target.username, "status": "Active"}},
                timestamp=off_hours_timestamp(self._rng),
            )
            technique = scenario.technique_ids[0].id

        return RawEvent(
            source_type=SourceType.AWS_CLOUDTRAIL,
            raw_payload=payload,
            ground_truth=GroundTruth(
                is_malicious=True,
                behavior_class=BehaviorClass.MALICIOUS,
                attack_technique=technique,
                scenario_id=scenario.scenario_id,
            ),
            partition_key=identity.user_id,
        )
