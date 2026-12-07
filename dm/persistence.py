"""Compatibility alias for storage.persistence."""
import sys
from storage import persistence as _module
from view.projection import public_progress
_module.public_progress = public_progress  # Historical dm.persistence entry point.
sys.modules[__name__] = _module
