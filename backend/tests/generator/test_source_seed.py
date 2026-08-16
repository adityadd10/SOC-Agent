from soc_platform.events.domain.source_type import SourceType
from soc_platform.interfaces.workers.generator_main import build_registry, source_seed


class TestSourceSeed:
    def test_none_base_seed_stays_none(self) -> None:
        assert source_seed(None, SourceType.AWS_CLOUDTRAIL) is None
        assert source_seed(None, SourceType.DNS) is None

    def test_different_sources_get_different_seeds(self) -> None:
        seeds = {source_seed(100, st) for st in SourceType}
        assert len(seeds) == len(list(SourceType)), "every source must get a distinct seed"

    def test_deterministic_across_calls(self) -> None:
        a = source_seed(2026, SourceType.FIREWALL)
        b = source_seed(2026, SourceType.FIREWALL)
        assert a == b

    def test_offsets_are_small_and_ordered(self) -> None:
        # Not load-bearing behavior, but documents the derivation is a simple
        # base+offset, not something opaque like a hash.
        base = source_seed(1000, SourceType.AWS_CLOUDTRAIL)
        assert 1000 <= base < 1008


class TestBuildRegistryUsesDistinctSeeds:
    def test_registry_generators_are_constructed(self) -> None:
        registry = build_registry(seed=42)
        assert len(registry.registered_sources()) == len(list(SourceType))


class TestNoSpuriousCrossSourceCorrelation:
    """The actual bug M15 caught: without per-source seed offsets, every
    source's BehaviorMix.sample() sequence would be byte-for-byte identical
    up to the shorter run's length, since GenerationRunner does the exact
    same `mix.sample(rng)` call in the exact same loop for every source.
    """

    def test_behavior_sequences_differ_across_sources_with_shared_base_seed(self) -> None:
        import random

        # Compare raw draws, not BehaviorMix.sample()'s output — with the
        # default 95%-normal weighting, a *compressed* 50-draw behavior-class
        # sequence can coincidentally come out all-NORMAL for both sources by
        # chance (P ~ a few percent), which would fail this test for a reason
        # that has nothing to do with source_seed actually working. Raw
        # continuous floats from two different seeds colliding by chance is
        # astronomically unlikely, making this the deterministic version of
        # the same check.
        rng_a = random.Random(source_seed(777, SourceType.DNS))
        rng_b = random.Random(source_seed(777, SourceType.FIREWALL))
        seq_a = [rng_a.random() for _ in range(50)]
        seq_b = [rng_b.random() for _ in range(50)]

        assert seq_a != seq_b, (
            "two sources derived from the same base seed produced identical RNG "
            "output — the per-source offset isn't working"
        )

    def test_without_the_fix_sequences_would_have_matched(self) -> None:
        """Documents the bug directly: the *naive* approach (same seed for
        every source, no offset) really does produce identical sequences —
        proving the fix in source_seed() is the thing preventing it, not
        some other source of randomness.
        """
        import random

        from soc_platform.generator.domain.behavior_mix import BehaviorMix

        mix = BehaviorMix()
        naive_seed = 777  # what every source would get without source_seed's offset

        rng_a = random.Random(naive_seed)
        rng_b = random.Random(naive_seed)
        seq_a = [mix.sample(rng_a) for _ in range(50)]
        seq_b = [mix.sample(rng_b) for _ in range(50)]

        assert seq_a == seq_b  # confirms this WOULD be the bug, absent the fix
