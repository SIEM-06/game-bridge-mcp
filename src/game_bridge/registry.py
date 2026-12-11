"""Finds game adapters: built in, installed as plugins, or named in an environment variable."""

from __future__ import annotations

import importlib
import os
from importlib.metadata import entry_points

from .adapter import GameAdapter

ENTRY_POINT_GROUP = "game_bridge.adapters"
ENV_ADAPTERS = "GAME_BRIDGE_ADAPTERS"

BUILTIN = {
    "tictactoe": "game_bridge.adapters.tictactoe:TicTacToe",
    "chess": "game_bridge.adapters.chess_game:Chess",
    "terminal": "game_bridge.adapters.terminal:Terminal",
    "minecraft": "game_bridge.adapters.minecraft_rcon:MinecraftRcon",
}


def _load(spec: str) -> type[GameAdapter]:
    module_name, _, class_name = spec.partition(":")
    if not class_name:
        raise ValueError(f"adapter spec {spec!r} must look like 'package.module:ClassName'")
    cls = getattr(importlib.import_module(module_name), class_name)
    if not (isinstance(cls, type) and issubclass(cls, GameAdapter)):
        raise TypeError(f"{spec} is not a GameAdapter subclass")
    if not cls.name:
        raise ValueError(f"{spec} must set a non-empty 'name'")
    return cls


def discover() -> tuple[dict[str, type[GameAdapter]], dict[str, str]]:
    """Return (adapters by name, load errors by spec).

    A broken plugin must not take the whole server down, so failures are collected
    and reported by list_games instead of raised.
    """
    adapters: dict[str, type[GameAdapter]] = {}
    errors: dict[str, str] = {}

    specs = list(BUILTIN.values())
    for ep in entry_points(group=ENTRY_POINT_GROUP):
        specs.append(ep.value)
    specs += [s.strip() for s in os.environ.get(ENV_ADAPTERS, "").split(",") if s.strip()]

    for spec in specs:
        try:
            cls = _load(spec)
        except Exception as exc:  # noqa: BLE001 - reported to the user, not swallowed
            errors[spec] = f"{type(exc).__name__}: {exc}"
            continue
        adapters[cls.name] = cls
    return adapters, errors
