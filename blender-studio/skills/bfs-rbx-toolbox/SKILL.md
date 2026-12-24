---
name: bfs-rbx-toolbox
description: "Use the RBX Toolbox Blender add-on (Gl2imm/RBX_Toolbox v7.12, installed in Blender 5.2) from the studio: list its operators, check each one against the policy, and run one safe operator headless into a new .blend under projects\\, with a record of every network attempt. Use when the owner asks to use the RBX Toolbox, the Roblox UGC template, chain or fur templates, its bounds, rig or attach helpers, or to check what the add-on can do. It never runs uploads, Roblox sign-in or imports, installs, updates or the paid AI texture fill."
---

# Blender Studio: the RBX Toolbox add-on as a tool

Run from `<blender-studio>`. Blender headless only (`blender -b --factory-startup`), never a live Blender.
The add-on is third-party (GPL). Its code is read, not trusted: every operator has a verdict, and a run records what happened.

## Steps

1. Read the policy: `python -m bfs.rbx_toolbox policy`. Four verdicts: ALLOW (run headless), REVIEW (offline by the code scan, never run here yet; needs `--allow-review`), GUI_ONLY (dialog or folder), NEVER (network, upload, sign-in, install, update, paid key, or the metre rule). Anything not in the table is refused.
2. Probe the installed add-on when its version or its operators matter: `python -m bfs.rbx_toolbox probe --out projects\_checks\rbx\probe_vNNN.json`. It enables the add-on, lists its operators and records every connect attempt. Use a new file name each time.
3. Scan the add-on's source: `python -m bfs.rbx_toolbox scan`. It lists network and dialog hits per module (a lower bound: a regex, not a proof).
4. Run one operator: `python -m bfs.rbx_toolbox run --op object.rbx_ugc_template --args "{\"action\": \"chain_1\"}" --out projects\_checks\rbx\runs\<new>.blend --report projects\_checks\rbx\runs\<new>.json`. It refuses the run before Blender starts if the policy says no. The report says `passed`, what was added, and every network attempt on the main thread (the operator's own; a fail).
5. Read the report and the log path it prints. A run passes only if the operator finished, the scene gained objects or collections, and no network was attempted during the operator.

## Verdicts, with the first run

| Verdict | Meaning | Example |
|---|---|---|
| ALLOW | Offline, scene-only, run headless. | `object.rbx_ugc_template` with `chain_1`, `chain_2`, `fur_sample`: appends a template collection from the add-on's `RBX_Templates.blend`. Run 2026-12-06: passed, 4 new objects, collection `Chain template 1`. |
| REVIEW | Offline by scan, not run here. | `object.button_cmr`, `object.rbx_attach_to_bone`, `object.rbx_lc_anim_v2`: each needs a check first. |
| GUI_ONLY | A dialog, a popover or a folder. | `object.rbx_terms_of_use`, `object.rbx_open_tmp_folder`. |
| NEVER | Network, upload, sign-in, install, update, paid key, or breaks the metre rule. | `object.button_wear` (downloads the R6 rig with `requests.get`), `rbx.upload`, `rbx.oauth2login`, `rbx.aifill_generate`, `object.rbx_operators` (exports at 0.01 and sets centimetres). |

The verdict and its reason live in `bfs\rbx_toolbox.py` (`POLICY`). A change to the policy needs a test in `bfs\tests\test_rbx_toolbox.py`.

## Facts measured (2026-12-06, Blender 5.2.2 LTS, RBX_Toolbox 7.12.0)

- 57 operators, all classified: 1 ALLOW, 20 REVIEW, 10 GUI_ONLY, 26 NEVER, 0 unclassified.
- Loading the add-on makes 3 connect attempts on the main thread, all refused by the recorder: 2 to GitHub (140.82.121.3:443, the update check) and 1 to a loopback port (127.0.0.1, not identified in the code scan). No request data was sent, because the connect was refused. So the add-on does try the network at load: its earlier note that it does not was wrong.
- The ALLOW operator's module has no network hit in the scan, and the run recorded none during the operator.

## Rules

- Never run a NEVER or GUI_ONLY operator, and never a REVIEW one without `--allow-review` and a report that says "not verified".
- Never upload, sign in, import from Roblox, install packages, update the add-on, or use the OpenAI key from this skill. The owner does those by hand, after his yes for each batch.
- Outputs go only to new files under `projects\`; the save guard refuses overwrites and OneDrive or Desktop paths.
- Roblox scale: the add-on's own FBX export uses 0.01 with centimetres, and its `set_unit` sets the scene to that. The studio's rule is 1 unit = 1 metre (Roblox: 1 stud = 0.28 m, see `bfs-export-targets`). So the add-on's export and unit operators are NEVER here; use `bfs\export.py` for files that go to Roblox.

## Evidence

- Unit tests: `python -I -m unittest discover -s bfs/tests -p "test_rbx_toolbox.py"`, 18 OK.
- Real probe: `projects\_checks\rbx\probe_v003.json` (copied to `bfs\tests\fixtures\rbx_probe_v003.json`).
- Real run: `projects\_checks\rbx\runs\rbx-chain1_v001.json` and `.blend`.
- Refusals checked: `object.button_wear` (NEVER) and `apply_fur` (argument not allowed) exit 2 before Blender starts.

## Not verified

- No REVIEW or GUI_ONLY operator has been run. The panel in the Blender window has not been looked at.
- The add-on's operators on the owner's R15 (CHR-020) and R6 (CHR-021) rigs: not run.
- The loopback connect's purpose: not identified.

Routes: `python skills\bfs-master\tools\plan.py match "use the rbx toolbox"`. Vault note: `06-Projects/Roblox/Tools/RBX-Toolbox-Addon`.
