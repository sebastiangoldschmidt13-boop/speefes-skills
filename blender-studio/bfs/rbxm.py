"""Read Roblox binary model files (.rbxm): instances, properties and parents. Pure Python, read only.

Used to take the real R15 character's part sizes and joints from the files installed with Roblox Studio
(bfs\\blender\\build_r15.py). Only the property types a rig needs are decoded; others are skipped.
    python -m bfs.rbxm extract [--file characterR15.rbxm] [--out data\\measured\\roblox-r15.json]

Format as published by the rbx-dom project: 32 byte header, then named chunks (META, SSTR, INST, PROP, PRNT, END),
each LZ4 block compressed or raw; integers byte-interleaved; floats with the sign bit rotated to the end.
"""

import argparse
import json
import os
import struct
import sys
from pathlib import Path

MAGIC = b"<roblox!"
ZSTD_MAGIC = b"\x28\xb5\x2f\xfd"


class RbxmError(ValueError):
    pass


MEASURED_SCHEMA = "bs.measured-rig.v1"
MEASURED = Path(__file__).resolve().parents[1] / "data" / "measured" / "roblox-r15.json"
METRES_PER_STUD = 0.28


def lz4_block(data, size) -> bytes:
    """Decompress one LZ4 block of known output size."""
    out = bytearray()
    i, n = 0, len(data)
    while i < n:
        token = data[i]
        i += 1
        length = token >> 4
        if length == 15:
            while True:
                extra = data[i]
                i += 1
                length += extra
                if extra != 255:
                    break
        out += data[i:i + length]
        i += length
        if i >= n:
            break
        offset = data[i] | (data[i + 1] << 8)
        i += 2
        if offset == 0 or offset > len(out):
            raise RbxmError("broken LZ4 data")
        length = token & 15
        if length == 15:
            while True:
                extra = data[i]
                i += 1
                length += extra
                if extra != 255:
                    break
        start = len(out) - offset
        for k in range(length + 4):          # may overlap what it is writing: byte by byte
            out.append(out[start + k])
    if len(out) != size:
        raise RbxmError(f"LZ4 gave {len(out)} bytes, expected {size}")
    return bytes(out)


class Reader:
    def __init__(self, data):
        self.d, self.i = data, 0

    def take(self, n):
        if self.i + n > len(self.d):
            raise RbxmError("the file ends early")
        part = self.d[self.i:self.i + n]
        self.i += n
        return part

    def u8(self):
        return self.take(1)[0]

    def u32(self):
        return struct.unpack("<I", self.take(4))[0]

    def string(self):
        return self.take(self.u32())

    def interleaved(self, n):
        """n unsigned 32 bit values stored as all first bytes, then all second bytes ... (big endian)."""
        raw = self.take(4 * n)
        return [(raw[i] << 24) | (raw[n + i] << 16) | (raw[2 * n + i] << 8) | raw[3 * n + i] for i in range(n)]

    def referents(self, n):
        total, out = 0, []
        for v in self.interleaved(n):
            total += (v >> 1) ^ -(v & 1)
            out.append(total)
        return out

    def floats(self, n):
        return [struct.unpack("<f", struct.pack("<I", ((v >> 1) | ((v & 1) << 31)) & 0xFFFFFFFF))[0]
                for v in self.interleaved(n)]


NORMALS = ((1, 0, 0), (0, 1, 0), (0, 0, 1), (-1, 0, 0), (0, -1, 0), (0, 0, -1))


def special_rotation(rid):
    """Rotation matrix (rows) for one of the 24 axis-aligned rotation ids."""
    x, y = NORMALS[(rid - 1) // 6], NORMALS[(rid - 1) % 6]
    z = (x[1] * y[2] - x[2] * y[1], x[2] * y[0] - x[0] * y[2], x[0] * y[1] - x[1] * y[0])
    return [[float(x[r]), float(y[r]), float(z[r])] for r in range(3)]


def values(reader, kind, n):
    """The n values of one property, or None when the type is not needed here."""
    if kind == 0x01:
        return [reader.string() for _ in range(n)]
    if kind == 0x02:
        return [bool(reader.u8()) for _ in range(n)]
    if kind == 0x04:
        return reader.floats(n)
    if kind in (0x03,):
        return [(v >> 1) ^ -(v & 1) for v in reader.interleaved(n)]
    if kind == 0x0E:
        x, y, z = reader.floats(n), reader.floats(n), reader.floats(n)
        return list(zip(x, y, z))
    if kind == 0x10:
        rotations = []
        for _ in range(n):
            rid = reader.u8()
            if rid:
                rotations.append(special_rotation(rid))
            else:
                m = struct.unpack("<9f", reader.take(36))
                rotations.append([list(m[0:3]), list(m[3:6]), list(m[6:9])])
        x, y, z = reader.floats(n), reader.floats(n), reader.floats(n)
        return [{"pos": (x[i], y[i], z[i]), "rot": rotations[i]} for i in range(n)]
    if kind == 0x12:
        return reader.interleaved(n)
    if kind == 0x13:
        return reader.referents(n)
    return None


def chunks(data):
    if data[:8] != MAGIC:
        raise RbxmError("not a binary Roblox model (.rbxm)")
    r = Reader(data)
    r.take(32)
    while r.i < len(data):
        name = r.take(4)
        packed, size = r.u32(), r.u32()
        r.take(4)
        if packed:
            body = r.take(packed)
            if body[:4] == ZSTD_MAGIC:
                raise RbxmError("this file is zstd compressed, which this reader does not handle")
            body = lz4_block(body, size)
        else:
            body = r.take(size)
        yield name, body
        if name == b"END\x00":
            return


def parse(data) -> dict:
    """{referent: {"class": name, "props": {name: value}, "parent": referent or -1}}."""
    classes, items, skipped = {}, {}, set()
    for name, body in chunks(data):
        r = Reader(body)
        if name == b"INST":
            cid = r.u32()
            cname = r.string().decode()
            r.u8()
            n = r.u32()
            refs = r.referents(n)
            classes[cid] = (cname, refs)
            for ref in refs:
                items[ref] = {"class": cname, "props": {}, "parent": -1}
        elif name == b"PROP":
            cid = r.u32()
            prop = r.string().decode()
            kind = r.u8()
            cname, refs = classes[cid]
            got = values(r, kind, len(refs))
            if got is None:
                skipped.add(f"{cname}.{prop} (type {kind:#x})")
                continue
            for ref, value in zip(refs, got):
                items[ref]["props"][prop] = value.decode("utf-8", "replace") if isinstance(value, bytes) else value
        elif name == b"PRNT":
            r.u8()
            n = r.u32()
            children, parents = r.referents(n), r.referents(n)
            for child, parent in zip(children, parents):
                if child in items:
                    items[child]["parent"] = parent
    return {"items": items, "skipped": sorted(skipped)}


def load(path) -> dict:
    return parse(Path(path).read_bytes())


# ---- the character rig ----------------------------------------------------------------------------------------------

def mat_mul(a, b):
    return [[sum(a[r][k] * b[k][c] for k in range(3)) for c in range(3)] for r in range(3)]


def mat_vec(m, v):
    return tuple(sum(m[r][k] * v[k] for k in range(3)) for r in range(3))


def compose(a, b):
    """CFrame a * b."""
    p = mat_vec(a["rot"], b["pos"])
    return {"pos": tuple(a["pos"][i] + p[i] for i in range(3)), "rot": mat_mul(a["rot"], b["rot"])}


def inverse(c):
    t = [[c["rot"][j][i] for j in range(3)] for i in range(3)]
    p = mat_vec(t, c["pos"])
    return {"pos": (-p[0], -p[1], -p[2]), "rot": t}


def rig(model) -> dict:
    """The character's parts and joints, placed by walking the joints out from the root part:
    {"root": name, "parts": {name: {"size", "cframe", "class", "mesh"}}, "joints": [{"name", "part0", "part1", "at"}]}.
    Reads Motor6D joints; when the file joins parts with AnimationConstraint or only attachments, pairs the
    "<Joint>RigAttachment" attachments the parts carry."""
    items = model["items"]
    parts, ref_name = {}, {}
    for ref, item in items.items():
        if item["class"] in ("Part", "MeshPart"):
            p = item["props"]
            name = p.get("Name", f"part{ref}")
            ref_name[ref] = name
            parts[name] = {"size": p.get("size") or p.get("Size"), "class": item["class"],
                           "mesh": p.get("MeshId") or p.get("MeshID"), "cframe": p.get("CFrame")}
    joints = []
    for item in items.values():
        if item["class"] == "Motor6D":
            p = item["props"]
            a, b = ref_name.get(p.get("Part0")), ref_name.get(p.get("Part1"))
            if a and b:
                joints.append({"name": p.get("Name", b), "part0": a, "part1": b, "c0": p["C0"], "c1": p["C1"]})
    if not joints:
        attachments = {}
        for item in items.values():
            if item["class"] == "Attachment" and str(item["props"].get("Name", "")).endswith("RigAttachment"):
                part = ref_name.get(item["parent"])
                if part:
                    attachments.setdefault(item["props"]["Name"][:-len("RigAttachment")], []).append(
                        (part, item["props"].get("CFrame")))
        reached = {"HumanoidRootPart"} if "HumanoidRootPart" in parts else {"LowerTorso"}
        grown = True
        while grown:
            grown = False
            for joint, ends in attachments.items():
                if len(ends) != 2:
                    continue
                (a, ca), (b, cb) = ends
                if b in reached and a not in reached:
                    a, ca, b, cb = b, cb, a, ca
                if a in reached and b not in reached:
                    joints.append({"name": joint, "part0": a, "part1": b, "c0": ca, "c1": cb})
                    reached.add(b)
                    grown = True
    if not joints:
        raise RbxmError("no joints found: this is not a rigged character")
    children = {j["part1"] for j in joints}
    root = next(j["part0"] for j in joints if j["part0"] not in children)
    placed = {root: {"pos": (0.0, 0.0, 0.0), "rot": [[1.0, 0, 0], [0, 1.0, 0], [0, 0, 1.0]]}}
    pending = list(joints)
    out_joints = []
    while pending:
        ready = [j for j in pending if j["part0"] in placed]
        if not ready:
            break
        for j in ready:
            at = compose(placed[j["part0"]], j["c0"])
            placed[j["part1"]] = compose(at, inverse(j["c1"]))
            out_joints.append({"name": j["name"], "part0": j["part0"], "part1": j["part1"], "at": at["pos"]})
            pending.remove(j)
    for name, cf in placed.items():
        parts[name]["cframe"] = cf
    return {"root": root, "parts": {n: p for n, p in parts.items() if n in placed}, "joints": out_joints}


# ---- the installed Studio --------------------------------------------------------------------------------------------

def studio_character(name="characterR15.rbxm", versions=None) -> Path:
    """The character file of the newest installed Roblox Studio (or player) that carries it."""
    root = Path(versions or Path(os.environ.get("LOCALAPPDATA", "")) / "Roblox" / "Versions")
    found = [p / "content" / "avatar" / name for p in root.glob("version-*")]
    found = [p for p in found if p.is_file()]
    if not found:
        raise RbxmError(f"no {name} under {root}: is Roblox Studio installed?")
    return max(found, key=lambda p: p.stat().st_mtime)


def humanoid_facts(model) -> dict:
    """HipHeight from the Humanoid, and the head's SpecialMesh scale when the head is drawn by one."""
    items = model["items"]
    out = {}
    for item in items.values():
        p = item["props"]
        if item["class"] == "Humanoid" and "HipHeight" in p:
            out["hip_height"] = p["HipHeight"]
        if item["class"] == "SpecialMesh" and items.get(item["parent"], {}).get("props", {}).get("Name") == "Head":
            out["head_mesh_scale"] = list(p.get("Scale", (1.0, 1.0, 1.0)))
        if item["class"] == "Attachment" and items.get(item["parent"], {}).get("props", {}).get("Name") == "Head":
            if p.get("Name") == "HatAttachment":
                out["head_half_height"] = abs(p["CFrame"]["pos"][1])
            if p.get("Name") == "FaceFrontAttachment":
                out["head_half_depth"] = abs(p["CFrame"]["pos"][2])
    return out


def measured(model, source: str) -> dict:
    """The rig as plain numbers in studs, Roblox axes (Y up, the character faces -Z). No mesh or texture is copied."""
    r = rig(model)
    facts = humanoid_facts(model)
    round3 = lambda v: [round(float(x), 5) + 0.0 for x in v]
    parts = {name: {"size": round3(p["size"]), "centre": round3(p["cframe"]["pos"])} for name, p in r["parts"].items()}
    if "Head" in parts and "head_half_height" in facts:
        d, h = 2 * facts["head_half_depth"], 2 * facts["head_half_height"]
        parts["Head"]["shown_size"] = round3((d, h, d))
    feet = min(parts[n]["centre"][1] - parts[n]["size"][1] / 2 for n in ("LeftFoot", "RightFoot"))
    root = parts[r["root"]]
    hip = root["centre"][1] - root["size"][1] / 2 - feet
    out = {"schema": MEASURED_SCHEMA, "id": "roblox-r15", "units": "stud", "metres_per_stud": METRES_PER_STUD,
           "source": source, "basis": "part sizes and joint places read from the file of the installed Roblox Studio",
           "keep": "Roblox names and proportions belong to Roblox: for Roblox work, kept on this PC",
           "root": r["root"], "parts": parts,
           "joints": [{"name": j["name"], "parent": j["part0"], "child": j["part1"], "at": round3(j["at"])}
                      for j in r["joints"]],
           "check": {"hip_height_file": facts.get("hip_height"), "hip_height_measured": round(hip, 5)}}
    return validate_measured(out)


def validate_measured(data) -> dict:
    if not isinstance(data, dict) or data.get("schema") != MEASURED_SCHEMA:
        raise RbxmError(f"schema must be {MEASURED_SCHEMA}")
    parts, joints = data.get("parts", {}), data.get("joints", [])
    for name, p in parts.items():
        if len(p.get("size", [])) != 3 or len(p.get("centre", [])) != 3 or min(p["size"]) <= 0:
            raise RbxmError(f"part {name}: size and centre must be three numbers, size above 0")
    children = [j["child"] for j in joints]
    if len(children) != len(set(children)) or any(j["parent"] not in parts or j["child"] not in parts for j in joints):
        raise RbxmError("every joint must join two known parts and no part may have two parents")
    if sorted(children + [data.get("root")]) != sorted(parts):
        raise RbxmError("every part but the root must hang from exactly one joint")
    check = data.get("check", {})
    want, got = check.get("hip_height_file"), check.get("hip_height_measured")
    if want is not None and abs(want - got) > 0.05:
        raise RbxmError(f"the parts do not stand as the file says: HipHeight {want}, measured {got}")
    return data


def load_measured(path=None) -> dict:
    return validate_measured(json.loads(Path(path or MEASURED).read_text(encoding="utf-8")))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.rbxm", description="measure the installed Roblox R15 character")
    sub = ap.add_subparsers(dest="command", required=True)
    e = sub.add_parser("extract", help="write part sizes and joints to data\\measured")
    e.add_argument("--file", help="a .rbxm to read (default: the installed Studio's characterR15.rbxm)")
    e.add_argument("--out", default=str(MEASURED))
    a = ap.parse_args(argv)
    try:
        src = Path(a.file) if a.file else studio_character()
        label = "/".join(src.parts[-4:]) if len(src.parts) >= 4 else src.name
        data = measured(load(src), label)
    except (RbxmError, OSError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    out = Path(a.out)
    if out.exists():
        print(f"error: {out} exists, give another --out", file=sys.stderr)
        return 1
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"out": str(out), "parts": len(data["parts"]), "joints": len(data["joints"]), **data["check"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
