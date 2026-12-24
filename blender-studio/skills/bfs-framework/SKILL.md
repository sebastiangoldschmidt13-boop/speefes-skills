---
name: bfs-framework
description: "The studio's layered way to think a job through and route it: intent, domain, framework stages, skills, tools, connectors (MCP) with allowed, limited or off, guardrails, and report, with a task sheet that only closes a stage with proof. Use when starting a multi-step studio job or when the user asks for a structured, layered plan or MCP routing."
---

# Blender Studio: layered thinking, tasks and routing

Run from `<blender-studio>`. Blender headless only.

## Steps

1. `python -m bfs.mind list`, then `python -m bfs.mind plan "<the request>" --out projects\<CODE>\plan.json`.
2. Work stage by stage; close each with its proof: `python -m bfs.mind done --plan <json> --stage <id> --evidence <file>`.
3. `python -m bfs.mind status --plan <json>`. Connector rules are in data\framework\layers.json.

## Limits

- It routes and records; it does not run the stages itself.
