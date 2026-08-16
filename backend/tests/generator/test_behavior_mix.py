import random

import pytest

from soc_platform.events.domain.behavior_class import BehaviorClass
from soc_platform.generator.domain.behavior_mix import BehaviorMix
from soc_platform.shared_kernel.domain.value_objects import DomainValueError


class TestBehaviorMixValidation:
    def test_default_weights_sum_to_one(self) -> None:
        BehaviorMix()  # must not raise

    def test_rejects_weights_not_summing_to_one(self) -> None:
        with pytest.raises(DomainValueError):
            BehaviorMix(weights={BehaviorClass.NORMAL: 0.5, BehaviorClass.SUSPICIOUS: 0.2})

    def test_rejects_negative_weight(self) -> None:
        with pytest.raises(DomainValueError):
            BehaviorMix(weights={BehaviorClass.NORMAL: 1.2, BehaviorClass.MALICIOUS: -0.2})

    def test_rejects_empty_weights(self) -> None:
        with pytest.raises(DomainValueError):
            BehaviorMix(weights={})


class TestBehaviorMixSample:
    def test_all_normal_always_samples_normal(self) -> None:
        mix = BehaviorMix(weights={BehaviorClass.NORMAL: 1.0})
        rng = random.Random(42)
        assert all(mix.sample(rng) == BehaviorClass.NORMAL for _ in range(50))

    def test_reproducible_with_same_seed(self) -> None:
        mix = BehaviorMix()
        samples_a = [mix.sample(random.Random(7)) for _ in range(100)]
        samples_b = [mix.sample(random.Random(7)) for _ in range(100)]
        assert samples_a == samples_b

    def test_distribution_roughly_matches_weights(self) -> None:
        mix = BehaviorMix(
            weights={
                BehaviorClass.NORMAL: 0.7,
                BehaviorClass.SUSPICIOUS: 0.2,
                BehaviorClass.MALICIOUS: 0.1,
            }
        )
        rng = random.Random(123)
        n = 20_000
        counts = {b: 0 for b in BehaviorClass}
        for _ in range(n):
            counts[mix.sample(rng)] += 1

        assert counts[BehaviorClass.NORMAL] / n == pytest.approx(0.7, abs=0.02)
        assert counts[BehaviorClass.SUSPICIOUS] / n == pytest.approx(0.2, abs=0.02)
        assert counts[BehaviorClass.MALICIOUS] / n == pytest.approx(0.1, abs=0.02)


class TestBehaviorMixParse:
    def test_parses_valid_spec(self) -> None:
        mix = BehaviorMix.parse("normal=0.9,suspicious=0.07,malicious=0.03")
        assert mix.weights[BehaviorClass.NORMAL] == 0.9
        assert mix.weights[BehaviorClass.SUSPICIOUS] == 0.07
        assert mix.weights[BehaviorClass.MALICIOUS] == 0.03

    def test_rejects_unknown_class(self) -> None:
        with pytest.raises(DomainValueError):
            BehaviorMix.parse("normal=1.0,extreme=0.0")

    def test_rejects_malformed_entry(self) -> None:
        with pytest.raises(DomainValueError):
            BehaviorMix.parse("normal:1.0")

    def test_rejects_non_numeric_weight(self) -> None:
        with pytest.raises(DomainValueError):
            BehaviorMix.parse("normal=high")
