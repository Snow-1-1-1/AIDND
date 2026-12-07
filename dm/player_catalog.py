"""Compatibility alias for view.player_catalog."""
import sys
from view import player_catalog as _module
sys.modules[__name__] = _module
