"""Compatibility alias for builder.growth_drafts."""
import sys
from builder import growth_drafts as _module
sys.modules[__name__] = _module
