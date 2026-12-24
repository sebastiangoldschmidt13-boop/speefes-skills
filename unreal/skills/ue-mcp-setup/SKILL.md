---
name: ue-mcp-setup
description: Turn on Unreal's MCP server for a project: enable the two plugins, start the server with the editor and write .mcp.json. Use once per project, or to change the port.
---

# MCP setup

The script is `tools/mcp_setup.py` in this skill's folder. It needs Python 3.9 or newer, no packages.

## Steps

1. Ask which `.uproject`. Close the editor: it overwrites its settings file when it exits.
2. Look first:

```
python tools/mcp_setup.py "path/to/Game.uproject" --dry-run
```

3. Show the listed files, get a yes, run it again without `--dry-run`.
4. Open the project, look for the MCP server line in the Output Log.
5. Restart Claude Code in the project folder, check `/mcp`, then call `list_toolsets`.

## What it changes

| File | Change |
|---|---|
| `Game.uproject` | enables `ModelContextProtocol` and `AllToolsets` |
| `Saved/Config/<Platform>Editor/EditorPerProjectUserSettings.ini` | `bAutoStartServer=True`, and the port if you set one |
| `.mcp.json` | adds `unreal-mcp` at `127.0.0.1`; other servers stay |

A file that was there before is copied to `<name>.bak` once. An existing `unreal-mcp-proxy` entry is left alone.

## Limits

It cannot tell whether your engine has these plugins. With a source build, pass `--mcp-dir` for the folder that holds `Engine/`.

## Origin

Adapted from Epic Games' "Unreal Engine Skills for Claude Code" 3.1.2 (MIT, see `LICENSE-EPIC`), in new wording. Not made or endorsed by Epic Games. **Not run against Unreal Engine here**: check what your engine really offers before you rely on a name below.

## Licence

Copyright (c) 2026 Speefe for the new parts: see `LICENSE`. What you make is yours.
