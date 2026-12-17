"""Offline content compliance checks."""

from .gate import Gate, gate_text
from .rules import RulesError

__all__ = ["Gate", "gate_text", "RulesError"]
__version__ = "1.0.0"
