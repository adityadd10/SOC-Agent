import pytest

from soc_platform.events.domain.behavior_class import BehaviorClass
from soc_platform.events.domain.source_type import SourceType
from soc_platform.generator.application.registry import GeneratorRegistry, UnregisteredSourceError
from soc_platform.generator.application.runner import GenerationRunner
from soc_platform.generator.domain.behavior_mix import BehaviorMix
from tests.generator.fakes import FakeSourceGenerator, InMemoryPublisher


class TestGeneratorRegistry:
    def test_unregistered_source_raises_clear_error(self) -> None:
        registry = GeneratorRegistry()
        with pytest.raises(UnregisteredSourceError, match="aws_cloudtrail"):
            registry.get(SourceType.AWS_CLOUDTRAIL)

    def test_register_and_get(self) -> None:
        registry = GeneratorRegistry()
        fake = FakeSourceGenerator()
        registry.register(SourceType.AWS_CLOUDTRAIL, fake)
        assert registry.get(SourceType.AWS_CLOUDTRAIL) is fake
        assert registry.registered_sources() == [SourceType.AWS_CLOUDTRAIL]


class TestGenerationRunner:
    async def test_runs_requested_count_and_publishes_each(self) -> None:
        generator = FakeSourceGenerator()
        publisher = InMemoryPublisher()
        mix = BehaviorMix(weights={BehaviorClass.NORMAL: 1.0})
        runner = GenerationRunner(generator, publisher, mix, seed=1)

        result = await runner.run(25)

        assert result.total == 25
        assert result.by_behavior_class[BehaviorClass.NORMAL] == 25
        assert len(publisher.published) == 25
        assert len(generator.calls) == 25

    async def test_rejects_non_positive_count(self) -> None:
        runner = GenerationRunner(FakeSourceGenerator(), InMemoryPublisher(), BehaviorMix())
        with pytest.raises(ValueError, match="count must be >= 1"):
            await runner.run(0)

    async def test_behavior_counts_reflect_the_mix(self) -> None:
        generator = FakeSourceGenerator()
        publisher = InMemoryPublisher()
        mix = BehaviorMix(weights={BehaviorClass.NORMAL: 0.5, BehaviorClass.MALICIOUS: 0.5})
        runner = GenerationRunner(generator, publisher, mix, seed=99)

        result = await runner.run(200)

        assert result.by_behavior_class[BehaviorClass.SUSPICIOUS] == 0
        assert (
            result.by_behavior_class[BehaviorClass.NORMAL]
            + result.by_behavior_class[BehaviorClass.MALICIOUS]
            == 200
        )
        # Published ground truth should match the sampled behavior class.
        malicious_published = [
            e for e in publisher.published if e.ground_truth and e.ground_truth.is_malicious
        ]
        assert len(malicious_published) == result.by_behavior_class[BehaviorClass.MALICIOUS]
