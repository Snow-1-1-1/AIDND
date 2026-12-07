"""Compatibility alias for view.projection."""
import sys
from view import projection as _module
sys.modules[__name__] = _module
