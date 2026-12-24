---
name: ue-live-editor
description: Work inside a running Unreal Editor over its MCP server: find the right toolset, change one thing, check it, save. Use when something has to be done in an open Unreal project.
---

# Live editor

The connection is called `unreal-mcp`, or `unreal-mcp-proxy` if the optional proxy is installed. No connection yet: use `ue-mcp-setup`.

## Find the tool

The server usually shows only three tools. Everything else is reached through them.

1. `list_toolsets`: what this project has.
2. `describe_toolset` on the likely one: read the exact argument names.
3. `call_tool` with `toolset_name`, `tool_name` and `arguments`.

Never guess a tool name or an argument. In a project you do not know, also call `AgentSkillToolset.ListSkills`; if one fits, load it with `GetSkills` and follow it over your own habits.

## Loop

1. **Look**: read the current state of what you are about to change.
2. **Save**: before a change that touches many assets, save and tell the owner. Not every change can be undone.
3. **Change one thing.** Do not overlap calls that touch the same asset or level.
4. **Check**: read the reply, then read the object again. No clear success means stop.
5. **Save** again.

## Watch for

- **Play-in-Editor** running: asset tools act differently. Stop it first.
- **C++ changed**: build with `LiveCodingToolset.CompileLiveCoding` and wait for it.
- **Several editors open**: make sure the one that answers is the right project before you change anything.
- **Running Python in the editor** (`ProgrammaticToolset.execute_tool_script`) can do anything to the project. Show the script and get a yes first.
- Any program on the same PC can reach the server. Do not run it on a shared machine or open the port to the network.

## When it fails

| You see | Do |
|---|---|
| No Unreal tools | Is the editor open? Is the server started (`ModelContextProtocol.StartServer` in its console)? |
| A toolset is missing | `ModelContextProtocol.RefreshTools`, then check its plugin is enabled in the `.uproject` |
| "Failed to listen on port" | Pick another port with `ue-mcp-setup --port`, restart editor and client |
| Calls hang | The editor is compiling, loading or playing: wait, then retry once |
| Proxy shows tools but calls fail | The list may be cached. Test with a read-only call, then reconnect the client |

## Origin

Adapted from Epic Games' "Unreal Engine Skills for Claude Code" 3.1.2 (MIT, see `LICENSE-EPIC`), in new wording. Not made or endorsed by Epic Games. **Not run against Unreal Engine here**: check what your engine really offers before you rely on a name below.

## Licence

Copyright (c) 2026 Speefe for the new parts: see `LICENSE`. What you make is yours.
