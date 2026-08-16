# Synthetic Event Generator

Framework built in Module M12. **All 8 v1 sources are real as of Module
M14** — 3 cloud (M13: AWS/Azure/GCP), 5 host/network (M14: Windows/Linux/
Firewall/VPN/DNS). Phase 3's only remaining piece is M15's bulk 100k+-event
run.

## The 8 generators

Each produces genuinely source-shaped payloads, not a generic flattened
format — deliberately, since Module M16's OCSF mapper needs the real
per-vendor field differences to map from:

| Source | Shape | File |
|---|---|---|
| `aws_cloudtrail` | Flat `eventName`/`userIdentity`/`eventSource` (real CloudTrail fields) | `infrastructure/aws_cloudtrail.py` |
| `azure_activity` | *Two* real schemas — sign-in log vs. Activity Log — modeled separately | `infrastructure/azure_activity.py` |
| `gcp_audit` | `protoPayload`-based Cloud Audit Log | `infrastructure/gcp_audit.py` |
| `windows_event` | EventID-keyed Security log (4624/4625/4688/4672/1102/4720/4732) | `infrastructure/windows_event.py` |
| `linux_syslog` | Parsed syslog record (host/process/pid/message/facility) | `infrastructure/linux_syslog.py` |
| `firewall` | Unified firewall log (action/src/dst/zone/rule_name) | `infrastructure/firewall.py` |
| `vpn` | Gateway connect/disconnect/auth_failed log | `infrastructure/vpn.py` |
| `dns` | Resolver query log (query_name/type/response_code/answers) | `infrastructure/dns.py` |

All 8 draw from one shared identity pool (`infrastructure/fixtures.py`, 10
synthetic people across 5 departments) so the same fake person shows up
consistently everywhere — logging in via AWS, then VPN, then triggering a
Windows event on their workstation, all as the same `Identity`.

## Scenario catalog (`domain/scenario_catalog.py`)

7 malicious scenarios, MITRE-tagged (technique IDs typed from general ATT&CK
knowledge, not verified against the live STIX registry — worth pinning when
M19 builds the real MITRE lookup). Several scenarios are **deliberately
reused across sources** — e.g. `logging_disabled` covers an AWS
`StopLogging`, a Windows event-log clear, and a Linux `systemctl stop
rsyslog` under one `scenario_id`, because it's the same attacker story
(covering tracks) regardless of which system it happens on. That's what lets
a future Correlation Agent (M26) spot a *campaign* spanning multiple sources
rather than treating each system's alerts in isolation:

- **Impossible travel login** (T1078/.004) — cloud + VPN
- **Logging disabled** (T1562.008, T1070.001, T1070.002) — cloud + Windows + Linux
- **Privilege escalation via policy** (T1098/.001) — cloud + Windows + Linux
- **New credential creation** (T1136.001/.003) — cloud + Windows + Linux
- **Brute force authentication** (T1110/.001) — Windows + Linux + VPN
- **Suspicious process execution** (T1059/.001) — Windows + Linux
- **C2 communication** (T1071/.004, T1105) — firewall + DNS

## Framework (M12) — what everything above is built on

- `domain/` — `SourceType`, `BehaviorClass`/`BehaviorMix`, `GroundTruth`,
  `RawEvent` (the exact envelope from `docs/architecture/03-event-schemas.md`
  §1), `Scenario`, and the two ports (`SourceGenerator`, `RawEventPublisher`).
- `application/` — `GeneratorRegistry`, `GenerationRunner`.
- `infrastructure/` — `KafkaRawEventPublisher`, publishing to
  `raw.<source_type>` (`docs/architecture/07-kafka-api-contract.md` §1).

Nothing in `domain/` or `application/` changed across M13 or M14 adding 8
generators — confirms the port abstraction from M12 actually works.

## Running it

```sh
python -m soc_platform.interfaces.workers.generator_main \
  --source aws_cloudtrail --count 1000 \
  --behavior-mix normal=0.95,suspicious=0.03,malicious=0.02 \
  --seed 42
```

Works for all 8 `--source` values. See `backend/tests/generator/` (unit, no
infra needed) and `backend/tests/integration/test_generator_kafka.py`
(publishes and reads back through a real Kafka broker).
