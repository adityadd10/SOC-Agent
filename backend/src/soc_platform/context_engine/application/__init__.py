"""`BuildContextUseCase` (Module M20) — the Context Engine's actual use case,
assembling the full UCSO from a `NormalizedEvent` via the ports Modules
M18-M20 defined in `domain/`. See `build_context.py`.
"""

from soc_platform.context_engine.application.build_context import BuildContextUseCase

__all__ = ["BuildContextUseCase"]
