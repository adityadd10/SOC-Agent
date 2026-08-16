"""Module M15's second half: validates the dataset `bulk_generate_main.py`
just wrote, by actually reading it back — not by trusting the generation
run's own summary counts, which could be right even if what landed on disk
is corrupt or malformed. Exits non-zero (and prints exactly what's wrong) if
any check fails, so this can gate the dataset being considered usable by
later modules.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path
from uuid import UUID

from soc_platform.events.domain.source_type import SourceType
from soc_platform.generator.domain.scenario_catalog import (
    BRUTE_FORCE_AUTHENTICATION,
    C2_COMMUNICATION,
    IMPOSSIBLE_TRAVEL_LOGIN,
    LOGGING_DISABLED,
    NEW_CREDENTIAL_CREATION,
    PRIVILEGE_ESCALATION_VIA_POLICY,
    SUSPICIOUS_PROCESS_EXECUTION,
)
from soc_platform.shared_kernel.domain.value_objects import DomainValueError, MitreTechniqueId

DATA_DIR = Path("data/generated")
MIN_TOTAL_EVENTS = 100_000
# Sampling variance tolerance: at the smallest per-source count (6,000, for
# gcp_audit) a 1.5% malicious weight means an *expected* ~90 malicious
# events — comfortably enough for a generous ±40% relative tolerance without
# false-failing on ordinary binomial variance, while still catching a
# genuinely broken mix (e.g. a mix that produced 0 malicious events, or 10x
# too many).
RELATIVE_TOLERANCE = 0.40

ALL_SCENARIO_IDS = {
    s.scenario_id
    for s in (
        IMPOSSIBLE_TRAVEL_LOGIN,
        LOGGING_DISABLED,
        PRIVILEGE_ESCALATION_VIA_POLICY,
        NEW_CREDENTIAL_CREATION,
        BRUTE_FORCE_AUTHENTICATION,
        SUSPICIOUS_PROCESS_EXECUTION,
        C2_COMMUNICATION,
    )
}


class ValidationError(Exception):
    pass


def _load_manifest() -> dict:
    manifest_path = DATA_DIR / "_manifest.json"
    if not manifest_path.exists():
        raise ValidationError(f"No manifest at {manifest_path} — run bulk_generate_main first")
    return json.loads(manifest_path.read_text())


def validate() -> dict:
    manifest = _load_manifest()
    errors: list[str] = []
    warnings: list[str] = []

    scenario_counts: Counter[str] = Counter()
    behavior_counts: Counter[str] = Counter()
    total_lines = 0

    for source in SourceType:
        path = DATA_DIR / f"{source.value}.jsonl"
        if not path.exists():
            errors.append(f"Missing file for source {source.value}: {path}")
            continue

        expected_total = manifest["sources"].get(source.value, {}).get("total")
        expected_behavior = manifest["sources"].get(source.value, {}).get("by_behavior_class", {})
        source_behavior_counts: Counter[str] = Counter()
        line_count = 0

        with path.open(encoding="utf-8") as f:
            for line_no, line in enumerate(f, start=1):
                line_count += 1
                total_lines += 1
                try:
                    record = json.loads(line)
                except json.JSONDecodeError as exc:
                    errors.append(f"{source.value}:{line_no}: invalid JSON ({exc})")
                    continue

                # --- envelope shape (docs/architecture/03-event-schemas.md §1) ---
                if record.get("source_type") != source.value:
                    errors.append(
                        f"{source.value}:{line_no}: source_type mismatch "
                        f"({record.get('source_type')!r})"
                    )
                try:
                    UUID(record["event_id"])
                except (KeyError, ValueError):
                    errors.append(f"{source.value}:{line_no}: invalid or missing event_id")
                if not record.get("raw_payload"):
                    errors.append(f"{source.value}:{line_no}: empty raw_payload")

                # --- ground truth (docs/architecture/03-event-schemas.md §4) ---
                gt = record.get("_synthetic_ground_truth")
                if gt is None:
                    errors.append(f"{source.value}:{line_no}: missing _synthetic_ground_truth")
                    continue

                behavior_class = gt.get("behavior_class")
                source_behavior_counts[behavior_class] += 1
                behavior_counts[behavior_class] += 1

                if gt.get("is_malicious") != (behavior_class == "malicious"):
                    errors.append(
                        f"{source.value}:{line_no}: is_malicious inconsistent with behavior_class"
                    )

                if behavior_class == "malicious":
                    technique = gt.get("attack_technique")
                    scenario_id = gt.get("scenario_id")
                    if not technique:
                        errors.append(
                            f"{source.value}:{line_no}: malicious event missing technique"
                        )
                    else:
                        try:
                            MitreTechniqueId(technique)
                        except DomainValueError:
                            errors.append(
                                f"{source.value}:{line_no}: malformed technique {technique!r}"
                            )
                    if not scenario_id:
                        errors.append(
                            f"{source.value}:{line_no}: malicious event missing scenario_id"
                        )
                    else:
                        scenario_counts[scenario_id] += 1

        if expected_total is not None and line_count != expected_total:
            errors.append(
                f"{source.value}: manifest says {expected_total} events, "
                f"file has {line_count} lines"
            )

        for behavior_class, expected_count in expected_behavior.items():
            actual = source_behavior_counts.get(behavior_class, 0)
            if expected_count > 0:
                relative_diff = abs(actual - expected_count) / expected_count
                if relative_diff > RELATIVE_TOLERANCE:
                    warnings.append(
                        f"{source.value}/{behavior_class}: expected ~{expected_count}, "
                        f"actual {actual} ({relative_diff:.0%} off)"
                    )

    if total_lines < MIN_TOTAL_EVENTS:
        errors.append(f"Total events {total_lines} < required minimum {MIN_TOTAL_EVENTS}")

    missing_scenarios = ALL_SCENARIO_IDS - set(scenario_counts.keys())
    if missing_scenarios:
        errors.append(f"Scenarios never generated: {sorted(missing_scenarios)}")

    return {
        "total_lines": total_lines,
        "behavior_counts": dict(behavior_counts),
        "scenario_counts": dict(scenario_counts),
        "errors": errors,
        "warnings": warnings,
    }


def main() -> None:
    report = validate()

    print(f"Total events validated: {report['total_lines']}")
    print(f"Behavior class distribution: {report['behavior_counts']}")
    print(f"Scenario coverage: {report['scenario_counts']}")

    if report["warnings"]:
        print(f"\n{len(report['warnings'])} warning(s):")
        for w in report["warnings"]:
            print(f"  ! {w}")

    if report["errors"]:
        print(f"\n{len(report['errors'])} ERROR(s):")
        for e in report["errors"][:50]:
            print(f"  x {e}")
        if len(report["errors"]) > 50:
            print(f"  ... and {len(report['errors']) - 50} more")
        sys.exit(1)

    print("\nDataset validation PASSED.")


if __name__ == "__main__":
    main()
