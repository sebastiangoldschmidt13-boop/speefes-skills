"""bfs.rbxm: the binary model reader on a small file built here, and on the installed Studio when there is one."""
import _env  # noqa: F401
import struct
import unittest

from bfs import rbxm


def interleave(values):
    return bytes((v >> shift) & 0xFF for shift in (24, 16, 8, 0) for v in values)


def zigzag_refs(refs):
    last, out = 0, []
    for r in refs:
        d = r - last
        last = r
        out.append(((d << 1) ^ (d >> 31)) & 0xFFFFFFFF)
    return interleave(out)


def floats(values):
    bits = [struct.unpack("<I", struct.pack("<f", v))[0] for v in values]
    return interleave([((b << 1) | (b >> 31)) & 0xFFFFFFFF for b in bits])


def string(text):
    data = text.encode()
    return struct.pack("<I", len(data)) + data


def chunk(name, body):
    return name.ljust(4, b"\x00") + struct.pack("<III", 0, len(body), 0) + body


def vec(rows):
    return b"".join(floats([r[i] for r in rows]) for i in range(3))


def cframes(positions):
    return bytes([2] * len(positions)) + vec(positions)           # rotation id 2: not turned


def synthetic(foot_y=-2.2, hip=1.35):
    """A root part and two feet hung on it by Motor6D joints, plus a Humanoid."""
    inst = lambda cid, name, refs: chunk(b"INST", struct.pack("<I", cid) + string(name) + b"\x00"
                                         + struct.pack("<I", len(refs)) + zigzag_refs(refs))
    prop = lambda cid, name, kind, body: chunk(b"PROP", struct.pack("<I", cid) + string(name) + bytes([kind]) + body)
    parts = [1, 2, 3]
    names = ["HumanoidRootPart", "LeftFoot", "RightFoot"]
    sizes = [(2.0, 2.0, 1.0), (1.0, 0.3, 1.0), (1.0, 0.3, 1.0)]
    body = rbxm.MAGIC + b"\x89\xff\x0d\x0a\x1a\x0a" + struct.pack("<HII", 0, 3, 6) + b"\x00" * 8
    body += inst(0, "Part", parts) + inst(1, "Motor6D", [4, 5]) + inst(2, "Humanoid", [6])
    body += prop(0, "Name", 0x01, b"".join(string(n) for n in names))
    body += prop(0, "size", 0x0E, vec(sizes))
    body += prop(1, "Name", 0x01, string("LeftAnkle") + string("RightAnkle"))
    body += prop(1, "Part0", 0x13, zigzag_refs([1, 1])) + prop(1, "Part1", 0x13, zigzag_refs([2, 3]))
    body += prop(1, "C0", 0x10, cframes([(-0.5, foot_y, 0.0), (0.5, foot_y, 0.0)]))
    body += prop(1, "C1", 0x10, cframes([(0.0, 0.0, 0.0), (0.0, 0.0, 0.0)]))
    body += prop(2, "HipHeight", 0x04, floats([hip]))
    body += chunk(b"PRNT", b"\x00" + struct.pack("<I", 2) + zigzag_refs([2, 3]) + zigzag_refs([1, 1]))
    return body + chunk(b"END", b"</roblox>")


class Lz4(unittest.TestCase):
    def test_a_match_that_overlaps_itself_is_copied_byte_by_byte(self):
        self.assertEqual(rbxm.lz4_block(bytes([0x22, ord("a"), ord("b"), 2, 0]), 8), b"abababab")

    def test_long_lengths_use_extra_bytes(self):
        data = bytes([0xF0, 5]) + b"x" * 20
        self.assertEqual(rbxm.lz4_block(data, 20), b"x" * 20)

    def test_a_broken_block_is_refused(self):
        with self.assertRaises(rbxm.RbxmError):
            rbxm.lz4_block(bytes([0x12, ord("a"), 9, 0]), 10)


class Reading(unittest.TestCase):
    def test_parts_joints_and_places(self):
        model = rbxm.parse(synthetic())
        rig = rbxm.rig(model)
        self.assertEqual(rig["root"], "HumanoidRootPart")
        self.assertEqual(len(rig["joints"]), 2)
        self.assertAlmostEqual(rig["parts"]["LeftFoot"]["cframe"]["pos"][1], -2.2, places=5)
        self.assertEqual(model["items"][2]["parent"], 1)

    def test_measured_agrees_with_the_file_hip_height(self):
        data = rbxm.measured(rbxm.parse(synthetic()), "synthetic")
        self.assertAlmostEqual(data["check"]["hip_height_measured"], 1.35, places=4)
        self.assertEqual(rbxm.validate_measured(data), data)

    def test_parts_that_stand_wrong_are_refused(self):
        with self.assertRaises(rbxm.RbxmError):
            rbxm.measured(rbxm.parse(synthetic(foot_y=-3.0)), "synthetic")

    def test_not_a_model_file(self):
        with self.assertRaises(rbxm.RbxmError):
            rbxm.parse(b"<roblox version=4></roblox>")

    def test_the_saved_measurements_are_valid(self):
        if not rbxm.MEASURED.is_file():
            self.skipTest("no measurements saved")
        data = rbxm.load_measured()
        self.assertEqual(len(data["parts"]), 16)
        self.assertEqual(len(data["joints"]), 15)


class Installed(unittest.TestCase):
    def test_the_installed_studio_character_reads(self):
        try:
            path = rbxm.studio_character()
        except rbxm.RbxmError as exc:
            self.skipTest(str(exc))
        data = rbxm.measured(rbxm.load(path), path.name)
        self.assertEqual(data["root"], "HumanoidRootPart")
        self.assertIn("LeftUpperArm", data["parts"])


if __name__ == "__main__":
    unittest.main()
