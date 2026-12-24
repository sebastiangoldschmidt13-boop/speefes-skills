# Speefe Unreal Pack

4 skills for Unreal Engine's built-in MCP server.

```
claude plugin marketplace add sebastiangoldschmidt13-boop/speefes-skills
claude plugin install speefes-unreal@speefes-skills
```

| Command | What it does |
|---|---|
| `/speefes-unreal:ue-live-editor` | Work inside a running Unreal Editor over its MCP server: find the right toolset, change one thing, check it, save. |
| `/speefes-unreal:ue-add-tool` | Give Claude a new action inside Unreal by writing a tool for the editor's toolset registry, in Python or C++. |
| `/speefes-unreal:ue-project-skill` | Write an Agent Skill that lives in an Unreal project or plugin, so the in-editor agent learns the team's way of doing a task. |
| `/speefes-unreal:ue-mcp-setup` | Turn on Unreal's MCP server for a project: enable the two plugins, start the server with the editor and write .mcp.json. |

You need Unreal Engine with the Unreal MCP plugin ([Epic's page](https://dev.epicgames.com/documentation/unreal-engine/unreal-mcp-in-unreal-editor)). Epic calls it experimental.

**Not run against Unreal Engine here.** Only the setup script was tested, on a dummy project folder.

Adapted from Epic Games' MIT-licensed "Unreal Engine Skills for Claude Code" 3.1.2 (see `LICENSE-EPIC`). Not made or endorsed by Epic Games. Unreal Engine is a trademark of Epic Games.
