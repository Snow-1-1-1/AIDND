"""Compatibility alias for books.spell_options."""
import sys
from books import spell_options as _module
sys.modules[__name__] = _module
