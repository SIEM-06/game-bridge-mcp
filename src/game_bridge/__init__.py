"""game-bridge-mcp: connect Claude to games through pluggable adapters."""

from .adapter import ErrorCode, GameAdapter, GameError, Observation

__all__ = ["ErrorCode", "GameAdapter", "GameError", "Observation"]
__version__ = "0.2.0"
