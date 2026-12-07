"""Compatibility alias for builder.growth_options."""
import sys
from builder import growth_options as _module
sys.modules[__name__] = _module
