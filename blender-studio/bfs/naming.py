"""Validators and next-version logic for every name pattern in CONTRACT.md.

Standard library only (it is imported from inside Blender too). Nothing here writes a file.
A new version always takes the next number; a name that already exists is never handed out again.
"""

import re
from pathlib import Path, PurePath

PROJECT_RE = re.compile(r"^[A-Z][A-Z0-9]{1,5}$")
SCENE_RE = re.compile(r"^SC(\d{2})$")
SHOT_RE = re.compile(r"^SH(\d{3})$")
TASK_RE = re.compile(r"^[a-z]{2,8}$")
VERSION_RE = re.compile(r"^v(\d{3})$")
SLUG_RE = re.compile(r"^[a-z0-9-]+$")
CHR_RE = re.compile(r"^CHR-(\d{3})$")
EXT_RE = re.compile(r"^[a-z0-9]{2,5}$")
PROVIDER_RE = re.compile(r"^[a-z0-9-]+$")
SOURCE_ID_RE = re.compile(r"^[A-Za-z0-9-]+$")

_CODE = r"(?P<code>[A-Z][A-Z0-9]{1,5})"
_SC = r"(?P<scene>SC\d{2})"
_SH = r"(?P<shot>SH\d{3})"

SHOT_FILE_RE = re.compile(rf"^{_CODE}_{_SC}_{_SH}_(?P<task>[a-z]{{2,8}})_v(?P<version>\d{{3}})\.(?P<ext>[a-z0-9]{{2,5}})$")
CHARACTER_FILE_RE = re.compile(r"^CHR-(?P<number>\d{3})_(?P<slug>[a-z0-9-]+)_v(?P<version>\d{3})\.(?P<ext>[a-z0-9]{2,5})$")
ANIMAL_FILE_RE = re.compile(r"^ANM-(?P<number>\d{3})_(?P<slug>[a-z0-9-]+)_v(?P<version>\d{3})\.(?P<ext>[a-z0-9]{2,5})$")
OBJECT_FILE_RE = re.compile(r"^OBJ-(?P<number>\d{3})_(?P<slug>[a-z0-9-]+)_v(?P<version>\d{3})\.(?P<ext>[a-z0-9]{2,5})$")
VOICE_LINE_RE = re.compile(rf"^{_CODE}_{_SC}_{_SH}_vo_(?P<index>\d{{3}})\.(?P<ext>wav|json)$")
SFX_CUE_RE = re.compile(rf"^{_CODE}_{_SC}_{_SH}_sfx_(?P<index>\d{{3}})_(?P<slug>[a-z0-9-]+)\.(?P<ext>[a-z0-9]{{2,5}})$")
LIBRARY_SOUND_RE = re.compile(r"^(?P<provider>[a-z0-9-]+)_(?P<source_id>[A-Za-z0-9-]+)_(?P<slug>[a-z0-9-]+)\.(?P<ext>[a-z0-9]{2,5})$")
RENDER_DIR_RE = re.compile(rf"^{_CODE}_{_SC}_{_SH}_render_v(?P<version>\d{{3}})$")
RENDER_MP4_RE = re.compile(rf"^{_CODE}_{_SC}_{_SH}_render_v(?P<version>\d{{3}})\.mp4$")
RENDER_FRAME_RE = re.compile(r"^frame_(?P<frame>\d{4})\.png$")


# ---- single-part validators -------------------------------------------------------------------

def is_project_code(value) -> bool:
    return isinstance(value, str) and bool(PROJECT_RE.match(value))


def is_scene(value) -> bool:
    m = SCENE_RE.match(value) if isinstance(value, str) else None
    return bool(m) and int(m.group(1)) >= 1


def is_shot(value) -> bool:
    """SH plus three digits in steps of 10: SH010, SH020 ... SH990."""
    m = SHOT_RE.match(value) if isinstance(value, str) else None
    return bool(m) and int(m.group(1)) >= 10 and int(m.group(1)) % 10 == 0


def is_task(value) -> bool:
    return isinstance(value, str) and bool(TASK_RE.match(value))


def is_version(value) -> bool:
    m = VERSION_RE.match(value) if isinstance(value, str) else None
    return bool(m) and int(m.group(1)) >= 1


def is_slug(value) -> bool:
    return isinstance(value, str) and bool(SLUG_RE.match(value))


def is_character_id(value) -> bool:
    return isinstance(value, str) and bool(CHR_RE.match(value))


# ---- builders ---------------------------------------------------------------------------------

def scene_id(number) -> str:
    """1 -> SC01, 'SC01' -> SC01, '1' -> SC01."""
    if isinstance(number, str) and SCENE_RE.match(number):
        value = number
    else:
        try:
            n = int(number)
        except (TypeError, ValueError):
            raise ValueError(f"not a scene number: {number!r}")
        if not 1 <= n <= 99:
            raise ValueError(f"scene number out of range 1..99: {n}")
        value = f"SC{n:02d}"
    if not is_scene(value):
        raise ValueError(f"not a valid scene: {value!r}")
    return value


def shot_id(number) -> str:
    """10 -> SH010, 'SH010' -> SH010. Shots go in steps of 10."""
    if isinstance(number, str) and SHOT_RE.match(number):
        value = number
    else:
        try:
            n = int(number)
        except (TypeError, ValueError):
            raise ValueError(f"not a shot number: {number!r}")
        if not 10 <= n <= 990 or n % 10:
            raise ValueError(f"shot numbers go in steps of 10 from 10 to 990: {n}")
        value = f"SH{n:03d}"
    if not is_shot(value):
        raise ValueError(f"not a valid shot: {value!r}")
    return value


def version_tag(n: int) -> str:
    if not isinstance(n, int) or not 1 <= n <= 999:
        raise ValueError(f"version must be 1..999: {n!r}")
    return f"v{n:03d}"


def _need(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def shot_prefix(code: str, scene: str, shot: str) -> str:
    _need(is_project_code(code), f"bad project code: {code!r}")
    return f"{code}_{scene_id(scene)}_{shot_id(shot)}"


def shot_file(code, scene, shot, task, version, ext="blend") -> str:
    _need(is_task(task), f"bad task: {task!r}")
    _need(EXT_RE.match(ext) is not None, f"bad extension: {ext!r}")
    return f"{shot_prefix(code, scene, shot)}_{task}_{version_tag(version)}.{ext}"


def character_id(number: int) -> str:
    _need(isinstance(number, int) and 1 <= number <= 999, f"character number must be 1..999: {number!r}")
    return f"CHR-{number:03d}"


def character_file(number, slug, version, ext="blend") -> str:
    _need(is_slug(slug), f"bad slug: {slug!r}")
    _need(EXT_RE.match(ext) is not None, f"bad extension: {ext!r}")
    return f"{character_id(number)}_{slug}_{version_tag(version)}.{ext}"


def animal_id(number: int) -> str:
    _need(isinstance(number, int) and 1 <= number <= 999, f"animal number must be 1..999: {number!r}")
    return f"ANM-{number:03d}"


def animal_file(number, slug, version, ext="blend") -> str:
    _need(is_slug(slug), f"bad slug: {slug!r}")
    _need(EXT_RE.match(ext) is not None, f"bad extension: {ext!r}")
    return f"{animal_id(number)}_{slug}_{version_tag(version)}.{ext}"


def object_id(number: int) -> str:
    _need(isinstance(number, int) and 1 <= number <= 999, f"object number must be 1..999: {number!r}")
    return f"OBJ-{number:03d}"


def object_file(number, slug, version, ext="blend") -> str:
    _need(is_slug(slug), f"bad slug: {slug!r}")
    _need(EXT_RE.match(ext) is not None, f"bad extension: {ext!r}")
    return f"{object_id(number)}_{slug}_{version_tag(version)}.{ext}"


def voice_line(code, scene, shot, index, ext="wav") -> str:
    _need(ext in ("wav", "json"), "a voice line is .wav with a .json sidecar")
    _need(isinstance(index, int) and 1 <= index <= 999, f"index must be 1..999: {index!r}")
    return f"{shot_prefix(code, scene, shot)}_vo_{index:03d}.{ext}"


def sfx_cue(code, scene, shot, index, slug, ext="wav") -> str:
    _need(is_slug(slug), f"bad slug: {slug!r}")
    _need(isinstance(index, int) and 1 <= index <= 999, f"index must be 1..999: {index!r}")
    return f"{shot_prefix(code, scene, shot)}_sfx_{index:03d}_{slug}.{ext}"


def library_sound(provider, source_id, slug, ext="wav") -> str:
    _need(PROVIDER_RE.match(provider) is not None, f"bad provider: {provider!r}")
    _need(SOURCE_ID_RE.match(source_id) is not None, f"bad source id: {source_id!r} (letters, digits, dashes)")
    _need(is_slug(slug), f"bad slug: {slug!r}")
    _need(EXT_RE.match(ext) is not None, f"bad extension: {ext!r}")
    return f"{provider}_{source_id}_{slug}.{ext}"


def render_dir_name(code, scene, shot, version) -> str:
    return f"{shot_prefix(code, scene, shot)}_render_{version_tag(version)}"


def render_mp4_name(code, scene, shot, version) -> str:
    return render_dir_name(code, scene, shot, version) + ".mp4"


def render_frame_name(frame: int) -> str:
    _need(isinstance(frame, int) and 0 <= frame <= 9999, f"frame must be 0..9999: {frame!r}")
    return f"frame_{frame:04d}.png"


# ---- classifier -------------------------------------------------------------------------------

def _semantic_problem(kind: str, fields: dict):
    """The regex says the shape is right; check the numbers (steps of 10, no zero, no v000)."""
    if "scene" in fields and not is_scene(fields["scene"]):
        return f"scene {fields['scene']} is not valid (SC01..SC99)"
    if "shot" in fields and not is_shot(fields["shot"]):
        return f"shot {fields['shot']} is not valid (steps of 10: SH010, SH020 ...)"
    if "version" in fields and int(fields["version"]) < 1:
        return "version must start at v001"
    if "index" in fields and int(fields["index"]) < 1:
        return "index must start at 001"
    if kind == "character-file":
        if int(fields["number"]) < 1:
            return "character number must start at CHR-001"
        if fields["ext"] != "blend":
            return "a character file is a .blend"
    if kind in ("animal-file", "object-file"):
        if int(fields["number"]) < 1:
            return "the number must start at 001 (ANM-001, OBJ-001)"
        if fields["ext"] != "blend":
            return "an animal or object file is a .blend"
    if kind == "shot-file" and fields["ext"] != "blend":
        return "a shot file is a .blend"
    return None


# render-mp4 must come before shot-file: "IKF_SC01_SH010_render_v001.mp4" also fits the shot-file shape
# (task "render"), and the more specific pattern has to win. A render_v001.blend is still a shot file.
_ORDER = (
    ("render-mp4", RENDER_MP4_RE),
    ("shot-file", SHOT_FILE_RE),
    ("character-file", CHARACTER_FILE_RE),
    ("animal-file", ANIMAL_FILE_RE),
    ("object-file", OBJECT_FILE_RE),
    ("voice-line", VOICE_LINE_RE),
    ("sfx-cue", SFX_CUE_RE),
    ("render-dir", RENDER_DIR_RE),
    ("render-frame", RENDER_FRAME_RE),
)

KINDS = tuple(k for k, _ in _ORDER) + ("library-sound",)


def classify(name, kind=None):
    """Return {'kind': ..., 'fields': {...}, 'ok': bool, 'problem': str|None} or None if nothing matches.

    `name` may be a bare file name or a path; the last part is judged. Library sounds look like
    'provider_source-id_slug.ext' and only count as such when the path runs through 'sfx-library',
    or when kind='library-sound' is given, so they cannot be mistaken for other names.
    """
    p = PurePath(str(name))
    base = p.name
    parts_lower = [x.lower() for x in p.parts]
    candidates = list(_ORDER)
    if kind == "library-sound" or "sfx-library" in parts_lower:
        candidates = [("library-sound", LIBRARY_SOUND_RE)]
    elif kind:
        candidates = [c for c in candidates if c[0] == kind]
    for k, rx in candidates:
        m = rx.match(base)
        if m:
            fields = m.groupdict()
            problem = _semantic_problem(k, fields)
            return {"kind": k, "fields": fields, "ok": problem is None, "problem": problem}
    return None


def check_name(name, kind=None):
    """(ok, message). ok is True only for a name that matches a CONTRACT pattern with sane numbers."""
    result = classify(name, kind)
    if result is None:
        return False, f"no CONTRACT pattern matches {PurePath(str(name)).name!r}"
    if not result["ok"]:
        return False, f"{result['kind']}: {result['problem']}"
    return True, result["kind"]


# ---- next version, scanning a folder ----------------------------------------------------------

def _versions_in(folder, regex) -> list:
    folder = Path(folder)
    found = []
    if folder.is_dir():
        for entry in folder.iterdir():
            m = regex.match(entry.name)
            if m:
                found.append(int(m.group("version")))
    return found


def next_version_number(folder, prefix: str, ext: str) -> int:
    """Highest existing `{prefix}_vNNN.{ext}` in folder plus one (1 when none)."""
    rx = re.compile(rf"^{re.escape(prefix)}_v(?P<version>\d{{3}})\.{re.escape(ext)}$")
    nxt = max(_versions_in(folder, rx), default=0) + 1
    if nxt > 999:
        raise ValueError("version 999 is the last one")
    return nxt


def next_shot_file(shot_dir, code, scene, shot, task, ext="blend", version=None):
    """(file name, version). Without `version` this is the next free number.
    An explicit version that already exists raises FileExistsError: nothing is overwritten."""
    prefix = f"{shot_prefix(code, scene, shot)}_{task}"
    _need(is_task(task), f"bad task: {task!r}")
    if version is None:
        version = next_version_number(shot_dir, prefix, ext)
    name = shot_file(code, scene, shot, task, version, ext)
    if (Path(shot_dir) / name).exists():
        raise FileExistsError(f"{name} already exists; the next free version is v{next_version_number(shot_dir, prefix, ext):03d}")
    return name, version


def next_character(library_dir, slug):
    """(number, version, file name) for a character slug in a library folder.

    A slug that already has files keeps its CHR number and takes the next version.
    A new slug takes the next free CHR number at v001."""
    _need(is_slug(slug), f"bad slug: {slug!r}")
    folder = Path(library_dir)
    numbers = {}
    mine = []
    if folder.is_dir():
        for entry in folder.iterdir():
            m = CHARACTER_FILE_RE.match(entry.name)
            if not m or m.group("ext") != "blend":
                continue
            n = int(m.group("number"))
            numbers.setdefault(n, set()).add(m.group("slug"))
            if m.group("slug") == slug:
                mine.append((n, int(m.group("version"))))
    if mine:
        number = mine[0][0]
        version = max(v for _, v in mine) + 1
    else:
        number = max(numbers, default=0) + 1
        version = 1
    if version > 999 or number > 999:
        raise ValueError("character library numbering is full")
    return number, version, character_file(number, slug, version)


def next_index(folder, pattern_prefix: str, ext: str) -> int:
    """Next `{prefix}_NNN....{ext}` index for voice lines and sfx cues (prefix without the index)."""
    rx = re.compile(rf"^{re.escape(pattern_prefix)}_(?P<index>\d{{3}})(?:_[a-z0-9-]+)?\.{re.escape(ext)}$")
    highest = 0
    folder = Path(folder)
    if folder.is_dir():
        for entry in folder.iterdir():
            m = rx.match(entry.name)
            if m:
                highest = max(highest, int(m.group("index")))
    if highest + 1 > 999:
        raise ValueError("index 999 is the last one")
    return highest + 1


def next_render_version(renders_dir, code, scene, shot) -> int:
    """Next render version, looking at both the frame folders and the mp4 files."""
    prefix = shot_prefix(code, scene, shot)
    rx = re.compile(rf"^{re.escape(prefix)}_render_v(?P<version>\d{{3}})(?:\.mp4)?$")
    nxt = max(_versions_in(renders_dir, rx), default=0) + 1
    if nxt > 999:
        raise ValueError("render version 999 is the last one")
    return nxt
