---
name: ue-add-tool
description: Give Claude a new action inside Unreal by writing a tool for the editor's toolset registry, in Python or C++. Use when the editor has no tool for the job yet.
---

# Add a tool

## Before you write

1. **Does it exist?** `list_toolsets`, or search the engine and project for folders named `Toolsets`. Generic property get and set already exist.
2. **Is it really narrow?** If it works for every asset, put it with the asset tools, not in one domain.
3. **Python or C++?** Python if the editor's Python API has what you need (search `Intermediate/PythonStub/unreal.py`, which needs Developer Mode on). C++ if it does not. If neither does, say so instead of working around it.

## Python

Copy the imports from a Python toolset that ships with your engine, then:

```python
@unreal.uclass()
class NamingTools(unreal.ToolsetDefinition):
    """Checks how assets are named."""

    @toolset_registry.tool_call
    @staticmethod
    def find_unprefixed(folder: str, prefix: str) -> list[str]:
        """Returns paths of assets under a folder whose name lacks the prefix.

        Args:
            folder: Content path such as /Game/Props.
            prefix: Expected start of the name, such as SM_.
        """
        if not prefix:
            raise ValueError("prefix must not be empty.")
        paths = unreal.EditorAssetLibrary.list_assets(folder, recursive=True)
        return [str(p) for p in paths if not str(p).rsplit("/", 1)[-1].startswith(prefix)]
```

Register it when the plugin loads (for example in `init_unreal.py`):

```python
unreal.ToolsetRegistry.register_toolset_class(NamingTools)
```

## C++

Derive from `UToolsetDefinition`, make each tool a `static` method with `UFUNCTION(meta = (AICallable))`, and register the class in `StartupModule` with `UToolsetRegistry::RegisterToolsetClass`. Unregister it in `ShutdownModule`.

## Rules

- Real types for arguments and results, not JSON packed into a string.
- A return means success. On failure raise (Python) or `RaiseScriptError` (C++). No success flags.
- If you can create or set something, offer the matching remove or get.
- Comments say only what the signature cannot: units, ranges, what empty means.

## Test

Write one test for the normal case and one for every error. Compile or reload, then in the editor: `AutomationTestToolset` `DiscoverTests` first, then `RunTests`, then read the results. Python toolsets need the package reloaded after each edit.

## Origin

Adapted from Epic Games' "Unreal Engine Skills for Claude Code" 3.1.2 (MIT, see `LICENSE-EPIC`), in new wording. Not made or endorsed by Epic Games. **Not run against Unreal Engine here**: check what your engine really offers before you rely on a name below.

## Licence

Copyright (c) 2026 Speefe for the new parts: see `LICENSE`. What you make is yours.
