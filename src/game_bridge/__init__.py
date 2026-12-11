"""game-bridge-mcp: connect Claude to games through pluggable adapters."""

from .adapter import GameAdapter, GameError, Observation

__all__ = ["GameAdapter", "GameError", "Observation"]
__version__ = "0.1.0"
