# game-bridge-mcp

<!-- mcp-name: io.github.SIEM-06/game-bridge-mcp -->

**Connect Claude to games.** An [MCP](https://modelcontextprotocol.io) server that gives Claude, or any MCP client, one small set of tools for playing games, and a one-file adapter interface for plugging in new ones.

[![tests](https://github.com/SIEM-06/game-bridge-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/SIEM-06/game-bridge-mcp/actions/workflows/ci.yml)
![python](https://img.shields.io/badge/python-3.10%2B-blue)
![license](https://img.shields.io/badge/license-MIT-green)

```
You:     Start a chess game against the medium opponent and play e4.

Claude:  [start_game game="chess" options={"opponent": "medium"}]
         [send_action action="e4"]

         You played e4. Opponent played Nf6.

         8 r n b q k b . r
         7 p p p p p p p p
         6 . . . . . n . .
         5 . . . . . . . .
         4 . . . . P . . .
         3 . . . . . . . .
         2 P P P P . P P P
         1 R N B Q K B N R
           a b c d e f g h

         Black answered with Alekhine's Defence. I'll push e5 to chase the knight...
```

## Why

Every "LLM plays game X" project rebuilds the same plumbing: start a session, show the state, list the legal moves, apply a move, report errors in a way the model can recover from. This project does that plumbing once. A game only has to answer four questions (how do I start, what can the player see, what is legal, what happens when they act), and it becomes playable from Claude Desktop, Claude Code, or any other MCP client.

## Games included

| Game | How it connects | Needs |
| --- | --- | --- |
| **Chess** | Full rules through [python-chess](https://github.com/niklasf/python-chess). Built-in opponents (random, easy, medium) or Stockfish over UCI. | the `chess` extra; Stockfish optional |
| **Terminal games** | Runs any terminal program in a pseudo-terminal with a virtual screen: text adventures, roguelikes such as NetHack, your own scripts. | Linux, macOS or WSL |
| **Minecraft: Java Edition** | Server commands over RCON, the server's own remote console protocol. | a server you operate, with RCON enabled |
| **Tic-tac-toe** | Pure Python, 100 lines. Doubles as the template for new adapters. | nothing |

## Quick start

You need Python 3.10+ and [uv](https://docs.astral.sh/uv/) (or pip).

**Claude Code**

```bash
claude mcp add games -- uvx --from "game-bridge-mcp[chess] @ git+https://github.com/SIEM-06/game-bridge-mcp" game-bridge-mcp
```

**Claude Desktop**: add this to `claude_desktop_config.json` and restart the app.

```json
{
  "mcpServers": {
    "games": {
      "command": "uvx",
      "args": ["--from", "game-bridge-mcp[chess] @ git+https://github.com/SIEM-06/game-bridge-mcp", "game-bridge-mcp"]
    }
  }
}
```

Then ask Claude: *"What games can you play? Start a chess game and play as black."*

**From a clone**

```bash
git clone https://github.com/SIEM-06/game-bridge-mcp
cd game-bridge-mcp
pip install -e ".[dev]"
pytest              # 29 tests
game-bridge-mcp     # starts the server on stdio
```

## Tools

The server exposes the same seven tools no matter which game is being played.

| Tool | What it does |
| --- | --- |
| `list_games` | Games on this server, whether each can start here, and their options |
| `start_game` | Opens a session and returns its id and first state |
| `get_state` | Current board, screen or log, without changing anything |
| `list_actions` | Legal moves right now, or the input format for free-form games |
| `send_action` | Plays one move, command or key press and returns the new state |
| `list_sessions` | Games currently open |
| `end_game` | Closes a session and releases its process or connection |

### Errors a model can recover from

A failed call comes back as an MCP tool error (`isError: true`) in two forms at once: a text block written as advice for the model, and a `structuredContent.error` object with a stable `code` for clients and agent loops that want to branch without parsing text. For an illegal move, the legal ones are included, so recovery takes one step:

```json
{
  "isError": true,
  "content": [{"type": "text", "text": "Error [illegal_action]: 'Ke2' is not a legal move here. Use list_actions to see the legal moves."}],
  "structuredContent": {
    "error": {
      "code": "illegal_action",
      "message": "'Ke2' is not a legal move here. Use list_actions to see the legal moves.",
      "details": {"legal_actions": ["Na3", "Nc3", "Nf3", "..."]}
    }
  }
}
```

| Code | Meaning | What to do |
| --- | --- | --- |
| `illegal_action` | The action is not valid in the current state | Pick from `details.legal_actions` |
| `blocked_action` | Valid, but forbidden by the server owner's policy | Do not retry; tell the user |
| `game_over` | The game has ended or its program exited | Start a new session |
| `bad_option` | A start option is unknown or has a bad value | Fix it using `details.accepted_options` |
| `unknown_game` | No game with that name | Choose from `details.available_games` |
| `game_unavailable` | The game cannot start on this machine | Tell the user what is missing |
| `session_not_found` | No open session with that id | Use an id from `details.open_sessions` |
| `too_many_sessions` | The session limit is reached | End one of `details.open_sessions` |
| `connection_failed` | The game's process or server could not be reached | Tell the user; retry later |
| `game_error` | Anything else an adapter reports | Read the message |

## Configuring the games

### Chess

Options for `start_game`: `color` (`white` / `black`), `opponent` (`easy`, `medium`, `random`, `stockfish`, `none`), `fen`, `seed`, `think_time`. For Stockfish, install it and make sure it is on `PATH`, or set `STOCKFISH_PATH`.

### Terminal games

The model can only launch programs you name in advance. Set `GAME_BRIDGE_TERMINAL_GAMES` to a JSON object of names and commands:

```json
{
  "mcpServers": {
    "games": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/SIEM-06/game-bridge-mcp", "game-bridge-mcp"],
      "env": {
        "GAME_BRIDGE_TERMINAL_GAMES": "{\"nethack\": \"nethack\", \"guess\": \"python3 /path/to/examples/number_guess.py\"}"
      }
    }
  }
}
```

Claude sends a line of text, `key:up` / `key:enter` / `key:ctrl+c` for single keys, or `keys:hjkl` for raw characters. Full-screen programs are rendered through a virtual 80x24 terminal, so Claude sees the screen as a person would; line-based programs return only the new output. An entry can also be an object: `{"command": "...", "cwd": "...", "mode": "screen"}`.

### Minecraft

In your server's `server.properties` set `enable-rcon=true` and an `rcon.password`, then give the bridge the connection details through the environment (the password never passes through the model):

```json
"env": {
  "MINECRAFT_RCON_PASSWORD": "your-rcon-password",
  "MINECRAFT_RCON_HOST": "127.0.0.1",
  "MINECRAFT_RCON_PORT": "25575"
}
```

Claude can then run server commands: `time set day`, `give @a minecraft:torch 16`, `setblock`, `fill`, `data get entity <player> Pos`, and so on. Server-control commands (`stop`, `op`, `ban`, `kick`, `whitelist` and similar, including when wrapped in `execute ... run`) are blocked unless you set `GAME_BRIDGE_MINECRAFT_ALLOW_ADMIN=1`.

RCON is a command console. It does not let Claude see the world or walk around as a player; that would need a bot client and is on the roadmap.

## Add your own game

An adapter is one class. This is a complete, working game:

```python
from game_bridge import ErrorCode, GameAdapter, GameError, Observation

class Counter(GameAdapter):
    name = "counter"
    title = "Counter"
    description = "Reach three. The only action is 'inc'."
    options = {}

    def start(self, **options):
        self.n = 0

    def observe(self):
        return Observation(f"n = {self.n}", game_over=self.n >= 3, result="win" if self.n >= 3 else None)

    def legal_actions(self):
        return [] if self.n >= 3 else ["inc"]

    def act(self, action):
        if action != "inc":
            raise GameError("Only 'inc' is allowed.", ErrorCode.ILLEGAL_ACTION)
        self.n += 1
        return "Incremented."
```

Load it without touching this repository by setting `GAME_BRIDGE_ADAPTERS=my_module:Counter`, or publish it as a package with a `game_bridge.adapters` entry point. The full guide is in [docs/writing-an-adapter.md](docs/writing-an-adapter.md).

## How it works

```mermaid
flowchart LR
    C[Claude or any MCP client] -- "MCP over stdio" --> S[game-bridge server<br/>7 generic tools]
    S --> M[Session manager]
    M --> A1[Chess adapter] --> E[python-chess / Stockfish]
    M --> A2[Terminal adapter] --> P[pseudo-terminal + virtual screen]
    M --> A3[Minecraft adapter] --> R[RCON socket]
    M --> A4[Your adapter]
```

Design choices worth knowing about:

- **The model never chooses what runs on your machine.** Programs, hosts and passwords come from the environment set by the person running the server. The model picks from names.
- **A broken plugin cannot take the server down.** Adapters that fail to import are reported by `list_games` and skipped.
- **Text first.** Every state is rendered as plain text a model can read directly, with a few structured fields (FEN, side to move) alongside.
- **Works with both major versions of the MCP Python SDK** (1.22+ and 2.x). The test suite drives the real server over stdio with raw JSON-RPC, so it does not depend on either client API.

## Testing status

`pytest` runs 29 tests: game rules, the terminal bridge against a real child process, the RCON client, and end-to-end MCP sessions against the server subprocess.

The terminal bridge was also tried by hand with NetHack 3.6.7 (character creation, map rendering, moving, saving).

One honest limit: the Minecraft adapter is tested against a protocol-level fake RCON server, not yet against a live Minecraft server. If you try it on a real one, an issue with the result is welcome either way.

## Responsible use

This project is for single-player games, games you host yourself, and games with official automation or modding interfaces. Do not use it to automate play in competitive or online multiplayer games: that breaks most games' terms of service, is unfair to other players, and can get your account banned. Adapters for that purpose will not be accepted.

## Roadmap

- Minecraft bot client (see and move in the world), tested against a live server
- Emulator adapter for homebrew and legally owned ROMs
- Screenshot + input adapter for games with no API
- Image content in observations for vision-capable models

## License

MIT. Note that the optional `chess` extra installs python-chess, which is GPL-3.0 licensed, and pyte (a dependency) is LGPL-3.0.
