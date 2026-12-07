"""Compatibility alias for builder.build_facts."""
import sys
from builder import build_facts as _module
sys.modules[__name__] = _module
