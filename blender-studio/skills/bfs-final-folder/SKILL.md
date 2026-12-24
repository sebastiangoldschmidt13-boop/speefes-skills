---
name: bfs-final-folder
description: "Deliver finished work into the owner's <Project>_Final folder (01_Video or 01_Roblox-Import, 02_Images, 03_Blender-Scene with scripts and tools, 04_Sound, 05_Roblox-Studio, README.md, <Project>.zip): check the layout, copy files in with a hash check and no silent replace, update the README so it names every image, pack the zip with testzip and size checks, and check again. Use when the user says save it to the folder, save all to the final folder, make the same folder like the others, put the images and everything there, substitute the old blend, rebuild or update the zip, or asks whether the delivery folder is complete."
---

# Blender Studio: final folder delivery

Run from `<blender-studio>`. Tool: `python -m bfs.finalfolder` (tests `bfs/tests/test_finalfolder.py`).
Framework note: `06-Projects/Blender-Studio/Frameworks/Final-Folder-Delivery` in the vault. The folders live in
`<your-folder>`.

## Why this skill exists

The studio save guard refuses OneDrive and Desktop paths, and these folders are there. `bfs.finalfolder` is the one
tool that writes outside the repo, and only inside a folder whose name ends in `_Final`. Never copy into these folders
with a bare shell command when this tool can do it.

## Route: step, tool, proof

1. **Check.** Run `python -m bfs.finalfolder check "<...>\<Project>_Final"` right before you change anything. Other sessions write these folders too. Proof: read every warning.
2. **Layout.** Make only the parts the project has: `02_Images`, and `03_Blender-Scene` with `scripts/` and `tools/`, plus `01_Video`, `04_Sound` or a Roblox part when they exist. The README says which parts are missing and why.
3. **Add.** `python -m bfs.finalfolder add <folder> --file <src> --as 02_Images/<Project>_<what>_<WxH>.png` (repeat `--file`/`--as` for more). Proof: "copied, hash ok" for each file.
   - Replacing a file needs `--replace`. Give it only when the owner asked for that file to be substituted.
   - Never delete a file in the folder. The owner does that, or says yes first.
3b. **Pack textures into a copied .blend.** Do this when the file was not packed before it was copied: run `python tools/finalfolder/run_pack.py <copied.blend> <folder it was made in>` (route `pack-blend-textures`; `tools/finalfolder/test_run_pack.py`). Use the copy only when PACK_REPORT says ok and nothing is left unpacked. Blender exits 0 even when the script fails.
4. **README.** Name every image (its name or its stem) and every scene file. Add honest limits, for example older stills made with earlier lighting. Use the Edit tool, not a bulk text replace: README line endings break bulk replaces.
5. **Pack.** Run `python -m bfs.finalfolder pack <folder>`. It writes a temp zip, runs testzip and compares sizes, then replaces the old zip. `*.blend1` backups stay out.
6. **Check again.** No "out of date" warning should remain. Report the file count and zip size.

## What goes in

- The finals at full size and at 1920x1080, with a `.jpg` copy.
- The raw render (8-bit) before the grade.
- Packed scene files.
- The scripts that built the scene and the studio tools they used.
- 16-bit masters and test renders stay in `renders/<CODE>/`. Say so.

## Owner's yes

- Any `--replace`.
- Any delete.
- Any change to another project's folder.
- Publishing or sending the folder anywhere.
