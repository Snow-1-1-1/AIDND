"""Compatibility alias for view.player_journal."""
import sys
from view import player_journal as _module
sys.modules[__name__] = _module
