---
name: ue-project-skill
description: Write an Agent Skill that lives in an Unreal project or plugin, so the in-editor agent learns the team's way of doing a task. Not for Claude Code skills.
---

# Project skill

An Unreal Agent Skill has two parts: a **description**, which decides whether it gets loaded, and **instructions**, which are read after that.

## Before you write

Call `AgentSkillToolset.ListSkills`, and `GetSkills` on anything close. Improve an existing skill rather than add a second one.

## Pick the home

- **Project only, no code:** an asset. `AgentSkillToolset.CreateSkill` with a folder such as `/Game/Skills/`, a PascalCase name, the description and the instructions. Change it with `UpdateSkill`.
- **Part of a code plugin:** a Python class, kept in source control with the plugin.

```python
import unreal
from toolset_registry.agent_skill import agent_skill


@agent_skill
class PropImportSkill(unreal.AgentSkill):
    """How this project imports props. Use when a new mesh comes into the game."""

    instructions = (
        "Props live in one folder per set.\n"
        "Check the size against the player before placing anything.\n"
    )
```

Import the file from the plugin's `skills/__init__.py`, and import that package from `init_unreal.py`.

## What to put in it

- Only what the agent cannot find out with a tool: the team's choices, the order of steps, the traps.
- No exact tool or property names that change between versions.
- Short. Every line is read on every use.

## Check

Read it back with `GetSkills`. Ask: would the description alone tell you when to load it?

## Origin

Adapted from Epic Games' "Unreal Engine Skills for Claude Code" 3.1.2 (MIT, see `LICENSE-EPIC`), in new wording. Not made or endorsed by Epic Games. **Not run against Unreal Engine here**: check what your engine really offers before you rely on a name below.

## Licence

Copyright (c) 2026 Speefe for the new parts: see `LICENSE`. What you make is yours.
