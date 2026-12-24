"""Finds the shader-script mistakes that fail silently: a colour ramp stop past 1.0, a four-value colour, a renamed Principled input.

    python -m bfs.shaderlint SCRIPT.py [MORE.py ...]            check Blender scripts (no Blender needed)
    python -m bfs.shaderlint --dump DUMP.json                    check a node dump made by bfs\\blender\\node_dump.py from a .blend

Blender does not complain about any of these; the material just renders wrong. Each one cost a real afternoon:

    SL001 error   a colour ramp stop whose position is a constant outside 0..1. Blender clamps ramp positions to 0..1, so a ramp
                  built with 1.55 and 1.75 collapses to two stops at 1.0 and the mask is never on (the moss that never showed).
                  Use a Map Range node for values that run past 1.
    SL002 warn    a ramp stop position computed from an expression that contains a constant outside 0..1 (1.55 - moss * 0.6).
    SL003 error   a ramp stop colour that is not a three-value (r, g, b): a helper that adds the alpha itself gets five values.
    SL004 error   `.position = c` with c outside 0..1.
    SL005 warn    a ramp whose stop positions do not rise.
    SL006 warn    an old Principled BSDF input name ("Specular", "Transmission", "Clearcoat", "Sheen", "Subsurface", "Emission"):
                  Blender 4 renamed them ("Specular IOR Level", "Transmission Weight", "Coat Weight", "Sheen Weight",
                  "Subsurface Weight", "Emission Color"). A helper that skips unknown names turns the typo into "no effect".

A node dump (from a saved scene) adds:
    SD001 error   a colour ramp whose stops collapsed (two stops share a position, or every stop sits at 0 or at 1)
    SD002 error   a Map Range node with From Min equal to From Max (a divide by zero: the output is stuck)
    SD003 warn    a plain Mix node with nothing linked to its factor and a factor of exactly 0 or 1 (it does nothing, or replaces its input;
                  a Multiply or other blend at factor 1 is normal and is left alone)
"""

import ast
import json
import sys
from pathlib import Path

OLD_NAMES = {
    "Specular": "Specular IOR Level", "Transmission": "Transmission Weight", "Clearcoat": "Coat Weight", "Clearcoat Roughness": "Coat Roughness",
    "Sheen": "Sheen Weight", "Subsurface": "Subsurface Weight", "Emission": "Emission Color",
}
RAMP_NAMES = {"_ramp", "ramp", "color_ramp", "make_ramp"}


def _const(node):
    """The number a node stands for when it is a plain constant (including a negative one), else None."""
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return float(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        v = _const(node.operand)
        return None if v is None else -v
    return None


def _numbers_in(node):
    return [float(n.value) for n in ast.walk(node) if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool)]


def _called_name(call):
    f = call.func
    return f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""


def check_source(source, filename="<script>"):
    """Findings for one script's text: a list of dicts {rule, level, line, message, file}."""
    try:
        tree = ast.parse(source)
    except SyntaxError as error:
        return [{"rule": "SL000", "level": "error", "line": error.lineno or 0, "message": f"not valid Python: {error.msg}", "file": filename}]
    out = []

    def add(rule, level, node, message):
        out.append({"rule": rule, "level": level, "line": getattr(node, "lineno", 0), "message": message, "file": filename})

    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and _called_name(node) in RAMP_NAMES:
            stops = None
            for arg in list(node.args) + [k.value for k in node.keywords]:
                if isinstance(arg, (ast.List, ast.Tuple)) and arg.elts and all(isinstance(e, ast.Tuple) and len(e.elts) == 2 for e in arg.elts):
                    stops = arg.elts
                    break
            if stops:
                positions = []
                for e in stops:
                    pos, colour = e.elts
                    c = _const(pos)
                    if c is not None:
                        positions.append(c)
                        if c < 0.0 or c > 1.0:
                            add("SL001", "error", pos, f"ramp stop position {c:g} is outside 0..1; Blender clamps it, so the stops collapse (use a Map Range node)")
                    else:
                        consts = [v for v in _numbers_in(pos) if v < 0.0 or v > 1.0]
                        if consts:
                            add("SL002", "warn", pos, f"ramp stop position is computed with {consts[0]:g}; check the result stays inside 0..1")
                    if isinstance(colour, ast.Tuple) and len(colour.elts) not in (3,):
                        add("SL003", "error", colour, f"ramp stop colour has {len(colour.elts)} values; the helper wants (r, g, b) and adds alpha itself")
                if len(positions) == len(stops) and any(b <= a for a, b in zip(positions, positions[1:])):
                    add("SL005", "warn", node, "ramp stop positions do not rise")
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Attribute) and t.attr == "position" for t in node.targets):
            c = _const(node.value)
            if c is not None and (c < 0.0 or c > 1.0):
                add("SL004", "error", node, f".position = {c:g} is outside 0..1")
        if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant) and isinstance(node.slice.value, str) and node.slice.value in OLD_NAMES:
            base = ast.unparse(node.value) if hasattr(ast, "unparse") else ""
            if "input" in base:
                add("SL006", "warn", node, f'input "{node.slice.value}" was renamed in Blender 4: use "{OLD_NAMES[node.slice.value]}"')
        if isinstance(node, ast.Call):
            for kw in node.keywords:
                if kw.arg is None and isinstance(kw.value, ast.Dict):                 # **{"Clearcoat": 1.0}
                    for key in kw.value.keys:
                        if isinstance(key, ast.Constant) and key.value in OLD_NAMES:
                            add("SL006", "warn", key, f'input "{key.value}" was renamed in Blender 4: use "{OLD_NAMES[key.value]}" (a helper that skips unknown names ignores it silently)')
    return sorted(out, key=lambda f: (f["line"], f["rule"]))


def check_files(paths):
    findings = []
    for p in paths:
        p = Path(p)
        findings.extend(check_source(p.read_text(encoding="utf-8"), str(p)))
    return findings


# ---------------------------------------------------------------- node dumps of a saved scene

def check_dump(dump):
    """Findings for a node dump: {"materials": {name: [{"name", "type", "ramp": [positions], "from_min", "from_max", "factor": v|None, "factor_linked": bool}]}}."""
    out = []
    for mat, nodes in (dump.get("materials") or {}).items():
        for n in nodes:
            where = f"{mat}/{n.get('name')}"
            ramp = n.get("ramp")
            if n.get("type") == "VALTORGB" and ramp:
                if len(ramp) >= 2 and (len(set(round(p, 6) for p in ramp)) < len(ramp) or all(p >= 0.999999 for p in ramp) or all(p <= 1e-6 for p in ramp)):
                    out.append({"rule": "SD001", "level": "error", "where": where, "message": f"colour ramp stops collapsed: positions {ramp}"})
            if n.get("type") == "MAP_RANGE" and n.get("from_min") is not None and n.get("from_min") == n.get("from_max") and not n.get("from_linked"):
                out.append({"rule": "SD002", "level": "error", "where": where, "message": f"Map Range From Min equals From Max ({n['from_min']}): the output is stuck"})
            if n.get("type") == "MIX" and n.get("blend", "MIX") == "MIX" and not n.get("factor_linked") and n.get("factor") in (0.0, 1.0):
                out.append({"rule": "SD003", "level": "warn", "where": where, "message": f"Mix with nothing on its factor and factor {n['factor']:g}: it does nothing or replaces its input"})
    return out


def format_findings(findings):
    lines = []
    for f in findings:
        loc = f"{f['file']}:{f['line']}" if "line" in f else f.get("where", "")
        lines.append(f"{f['rule']} {f['level']:<5} {loc}  {f['message']}")
    errs = sum(1 for f in findings if f["level"] == "error")
    lines.append(f"{len(findings)} finding(s), {errs} error(s)")
    return "\n".join(lines)


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    try:
        if argv[:1] == ["--dump"]:
            findings = check_dump(json.loads(Path(argv[1]).read_text(encoding="utf-8")))
        else:
            if not argv:
                print("usage: python -m bfs.shaderlint SCRIPT.py [...]  |  --dump DUMP.json", file=sys.stderr)
                return 2
            findings = check_files(argv)
        print(format_findings(findings))
        return 1 if any(f["level"] == "error" for f in findings) else 0
    except (OSError, IndexError, json.JSONDecodeError) as error:
        print(f"shaderlint: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
