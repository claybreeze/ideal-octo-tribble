"""Phase 0 municipal benchmark model (pure Python / pandas; no web or DB imports)."""
from .benchmark import BenchmarkResult, build_benchmark  # noqa: F401
from .ratio_specs import SPECS, OUTLIER_Z, UIFW_PCT_OPEX_THRESHOLD  # noqa: F401

__all__ = ["build_benchmark", "BenchmarkResult"]
