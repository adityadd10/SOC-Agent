from __future__ import annotations

import pytest

from soc_platform.evaluation.domain.sampling import select_stratified_subset
from soc_platform.events.domain.behavior_class import BehaviorClass
from soc_platform.events.domain.ground_truth import GroundTruth
from soc_platform.events.domain.raw_event import RawEvent
from soc_platform.events.domain.source_type import SourceType


def _event(behavior_class: BehaviorClass) -> RawEvent:
    return RawEvent(
        source_type=SourceType.DNS,
        raw_payload={"query": "example.com"},
        ground_truth=GroundTruth(
            is_malicious=behavior_class == BehaviorClass.MALICIOUS,
            behavior_class=behavior_class,
        ),
    )


class TestSelectStratifiedSubset:
    def test_draws_exactly_per_class_from_each_of_the_three_classes(self) -> None:
        candidates = (
            [_event(BehaviorClass.NORMAL) for _ in range(20)]
            + [_event(BehaviorClass.SUSPICIOUS) for _ in range(20)]
            + [_event(BehaviorClass.MALICIOUS) for _ in range(20)]
        )

        selected = select_stratified_subset(candidates, per_class=5, seed=1)

        counts = {c: 0 for c in BehaviorClass}
        for event in selected:
            counts[event.ground_truth.behavior_class] += 1
        assert counts == {c: 5 for c in BehaviorClass}
        assert len(selected) == 15

    def test_deterministic_given_the_same_seed(self) -> None:
        candidates = [_event(BehaviorClass.MALICIOUS) for _ in range(30)]
        first = select_stratified_subset(candidates, per_class=5, seed=42)
        second = select_stratified_subset(candidates, per_class=5, seed=42)
        assert [e.event_id for e in first] == [e.event_id for e in second]

    def test_different_seeds_can_select_different_events(self) -> None:
        candidates = [_event(BehaviorClass.MALICIOUS) for _ in range(30)]
        first = select_stratified_subset(candidates, per_class=5, seed=1)
        second = select_stratified_subset(candidates, per_class=5, seed=2)
        assert {e.event_id for e in first} != {e.event_id for e in second}

    def test_honestly_returns_fewer_than_requested_when_a_class_is_short(self) -> None:
        candidates = [_event(BehaviorClass.MALICIOUS) for _ in range(2)]

        selected = select_stratified_subset(candidates, per_class=5, seed=1)

        assert len(selected) == 2

    def test_raises_on_an_unlabeled_event(self) -> None:
        unlabeled = RawEvent(source_type=SourceType.DNS, raw_payload={"query": "example.com"})
        with pytest.raises(ValueError, match="ground_truth"):
            select_stratified_subset([unlabeled], per_class=1, seed=1)
