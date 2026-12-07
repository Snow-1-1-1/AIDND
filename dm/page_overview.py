"""Compatibility alias for books.page_overview."""
import sys
from books import page_overview as _module
sys.modules[__name__] = _module
