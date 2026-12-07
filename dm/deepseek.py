"""Compatibility alias for llm.deepseek."""
import sys
from llm import deepseek as _module
sys.modules[__name__] = _module
