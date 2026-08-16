"""Structural policy/confidence/permission constants Layer 7's checks
enforce (`application/checkers.py`) — docs/architecture/01-system-
architecture.md's Layer 7 section names the exact example this module
implements verbatim: "never auto-suppress anything touching a Tier-0
asset."

**Declared as real Python constants now, loadable from an editable policy
config file later** — the same "mechanism is real starting now; the
specific numbers moving to an external, non-code source is real but
deferred work" pattern this project used for M19's mock TI/GeoIP services.
docs/architecture/02-folder-structure.md's `validation/infrastructure/ #
policy config loader` note names this exact seam; there is no
`validation/infrastructure/` in M31 because there is nothing to load from
yet, not because the loader was forgotten.
"""

from __future__ import annotations

from soc_platform.context_engine.domain.models import AssetCriticality

# Layer 7's own worked example, implemented exactly: a Tier-0 asset's event
# may never be silently suppressed.
SUPPRESS_FORBIDDEN_ASSET_TIERS = (AssetCriticality.TIER0,)

# Minimum Decision confidence required before an action is allowed to
# proceed without the confidence check itself forcing human review.
# `escalate` has no floor — routing to a human is always the safe choice
# regardless of confidence. `suppress` requires enough confidence that
# silently dropping the event is actually justified. `auto_remediate_
# candidate` requires the most confidence of the three, since it's the
# most consequential recommendation even though M29's floor already means
# a human still approves it before anything executes.
MIN_CONFIDENCE_BY_ACTION: dict[str, float] = {
    "escalate": 0.0,
    "suppress": 0.3,
    "auto_remediate_candidate": 0.7,
}
DEFAULT_MIN_CONFIDENCE = 0.5
