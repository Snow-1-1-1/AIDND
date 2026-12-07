"""Compatibility alias for books.dmg_facts."""
import sys
from books import dmg_facts as _module
sys.modules[__name__] = _module
