---
name: bfs-opensoundlibrary
description: "Search opensoundlibrary.com for free sounds, read each sound's real licence, and fetch single files with a ledger row and a credit line, through the CLI-Anything harness cli-anything-opensoundlibrary or the sfxlab provider. Use when a Blender Studio, video-editing, Roblox or Minecraft task needs a real recording (footsteps, doors, ambience, drones, UI, voice), when the owner names opensoundlibrary.com, or when a sound's licence or credit must be checked before use."
---

# Blender Studio: OpenSoundLibrary search and fetch

Run from `<blender-studio>`. Note: `06-Projects/Blender-Studio/Sound-Lab/OpenSoundLibrary`. Provider: `sfxlab\providers\opensoundlibrary.py` (also `python -m sfxlab search "<words>" --provider opensoundlibrary`). Harness: `cli-anything\opensoundlibrary\agent-harness` (install with `pip install -e .` there, or run `python -m cli_anything.opensoundlibrary` from that folder).

## Commands

```
cli-anything-opensoundlibrary --json search "door slam" --licence cc0,by --max-seconds 10
cli-anything-opensoundlibrary --json info <slug>
cli-anything-opensoundlibrary fetch <slug> --credits CREDITS.txt     only when the owner asked; one file
cli-anything-opensoundlibrary categories
cli-anything-opensoundlibrary server status
```

A bare run opens the REPL; always pass a command in scripts and tests.

## Rules (from the site's terms and our licence rules)

- Never call the site's own download button (it sends you to a captcha) and never work around it. `fetch` takes the file from the original licensor's host (Freesound CDN, archive.org, Wikimedia) only; a sound stored only on the site is listed for the owner to download by hand.
- The licence comes from the sound page (`info`), not from the search badge. CC0 and CC BY are usable; CC BY needs a credit; BY-SA waits for the owner; NC, ND and unknown are refused.
- One request every 1.5 s, results cached a day. No bulk crawl.
- The API needs the owner's key in `OSL_API_KEY`. Never create an account, never store a key.
- Search is fuzzy: read titles, durations and authors; audition before use. Freesound previews are about 128 kbps MP3.
- Fetched sounds are never uploaded to Roblox or posted without the owner's yes.

## After fetching

Decode to 48 kHz mono WAV and use `bfs-real-sound-3d`. Record the ledger row and credit line in the delivery folder's `SOUND_SOURCES.md` and `CREDITS.txt`.

## Tests

`python -m unittest discover -s sfxlab/tests -p "test_opensoundlibrary.py"` (fixtures saved from the live pages on 2026-12-06).
