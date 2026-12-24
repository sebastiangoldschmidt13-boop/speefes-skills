"""Turn on Unreal's MCP server for one project: plugins, auto-start and .mcp.json.

    python mcp_setup.py Game.uproject [--port 8000] [--mcp-dir DIR] [--dry-run]

Close the editor first: it rewrites its settings file when it exits.
"""
import argparse
import json
import platform
import re
import sys
from pathlib import Path

PLUGINS = ("ModelContextProtocol", "AllToolsets")
SECTION = "[/Script/ModelContextProtocolEngine.ModelContextProtocolSettings]"
EDITOR_DIR = {"Windows": "WindowsEditor", "Darwin": "MacEditor", "Linux": "LinuxEditor"}


def read(path):
    """Text and encoding of a file. Unreal writes some .ini files as UTF-16."""
    raw = path.read_bytes()
    enc = "utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig" if raw[:3] == b"\xef\xbb\xbf" else "utf-8"
    return raw.decode(enc).replace("\r\n", "\n"), enc


def with_plugins(project):
    plugins = project.setdefault("Plugins", [])
    for name in PLUGINS:
        entry = next((p for p in plugins if p.get("Name") == name), None)
        if entry is None:
            plugins.append({"Name": name, "Enabled": True})
        else:
            entry["Enabled"] = True
    return project


def with_settings(text, values):
    """Set keys inside SECTION and leave every other line alone."""
    lines = text.split("\n") if text else []
    if SECTION not in lines:
        if lines and lines[-1] != "":
            lines.append("")
        return "\n".join(lines + [SECTION] + [f"{k}={v}" for k, v in values.items()]) + "\n"
    start = lines.index(SECTION) + 1
    end = next((i for i in range(start, len(lines)) if lines[i].startswith("[")), len(lines))
    body = lines[start:end]
    for key, value in values.items():
        found = [i for i, line in enumerate(body) if line.split("=")[0].strip() == key]
        if found:
            body[found[-1]] = f"{key}={value}"
        else:
            last = max((i for i, line in enumerate(body) if line.strip()), default=-1)
            body.insert(last + 1, f"{key}={value}")
    return "\n".join(lines[:start] + body + lines[end:])


def with_server(config, port):
    """Add the unreal-mcp entry. A proxy entry already in place is left as the only one."""
    servers = config.setdefault("mcpServers", {})
    if "unreal-mcp-proxy" not in servers:
        servers["unreal-mcp"] = {"type": "http", "url": f"http://127.0.0.1:{port}/mcp"}
    return config


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("uproject")
    ap.add_argument("--port", type=int, help="default: the port already set for the project, else 8000")
    ap.add_argument("--mcp-dir", help="where .mcp.json goes; default: next to the .uproject (source builds: beside Engine/)")
    ap.add_argument("--dry-run", action="store_true", help="say what would change and write nothing")
    a = ap.parse_args(argv)

    uproject = Path(a.uproject).resolve()
    if uproject.suffix != ".uproject" or not uproject.is_file():
        raise SystemExit(f"not a .uproject file: {uproject}")
    if a.port is not None and not 1 <= a.port <= 65535:
        raise SystemExit("--port must be 1 to 65535")
    root = uproject.parent
    ini = root / "Saved" / "Config" / EDITOR_DIR.get(platform.system(), "WindowsEditor") / "EditorPerProjectUserSettings.ini"
    mcp = (Path(a.mcp_dir).resolve() if a.mcp_dir else root) / ".mcp.json"

    # read and parse everything before the first write, so a broken file changes nothing
    values = {"bAutoStartServer": "True"}
    ini_text, ini_enc = read(ini) if ini.exists() else ("", "utf-8")
    old_port = re.search(r"^ServerPortNumber=(\d+)", ini_text, re.M)
    port = a.port or (int(old_port.group(1)) if old_port else 8000)
    if a.port and (a.port != 8000 or old_port):
        values["ServerPortNumber"] = str(port)
    try:
        old_project = json.loads(read(uproject)[0])
        old_config = json.loads(read(mcp)[0]) if mcp.exists() else {}
    except json.JSONDecodeError as e:
        raise SystemExit(f"a project file is not valid JSON, nothing was changed: {e}")

    changes = []
    new_project = with_plugins(json.loads(json.dumps(old_project)))
    if new_project != old_project:
        changes.append((uproject, json.dumps(new_project, indent="\t") + "\n", "utf-8"))
    new_ini = with_settings(ini_text, values)
    if new_ini != ini_text:
        changes.append((ini, new_ini, ini_enc))
    new_config = with_server(json.loads(json.dumps(old_config)), port)
    if new_config != old_config:
        changes.append((mcp, json.dumps(new_config, indent=2) + "\n", "utf-8"))

    if not a.dry_run:
        for path, text, enc in changes:
            path.parent.mkdir(parents=True, exist_ok=True)
            backup = path.with_name(path.name + ".bak")
            if path.exists() and not backup.exists():
                backup.write_bytes(path.read_bytes())
            path.write_text(text, encoding=enc)
    print("RESULT " + json.dumps({"dry_run": a.dry_run, "changed": [str(p) for p, _, _ in changes],
                                  "proxy_kept": "unreal-mcp-proxy" in old_config.get("mcpServers", {})}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
