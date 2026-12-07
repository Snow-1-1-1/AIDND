"""Compatibility alias for view.reference_service."""
import sys
from view import reference_service as _module
sys.modules[__name__] = _module
