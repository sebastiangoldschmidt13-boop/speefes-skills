"""bfs: the Blender Studio pipeline (naming, projects, headless Blender runs, characters, hand-off).

Only the standard library is imported at package level, so the Blender-side scripts can import
`bfs.naming`, `bfs.saveguard` and `bfs.curves` from inside Blender's own Python.
"""

__version__ = "0.1.0"
