"""Compatibility alias for builder.quick_build."""
import sys
from builder import quick_build as _module
sys.modules[__name__] = _module
