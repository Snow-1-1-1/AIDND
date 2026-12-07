"""Compatibility alias for builder.growth_pending."""
import sys
from builder import growth_pending as _module
sys.modules[__name__] = _module
