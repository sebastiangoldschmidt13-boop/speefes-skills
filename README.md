<p align="center"><img src="results/banner.png" width="100%" alt="Speefe's Skills: video, Blender and Unreal skills for Claude Code"></p>

# Speefe's Skills

Skills for [Claude Code](https://code.claude.com) that make videos, thumbnails and 3D work, and help in Unreal Engine. You say what you want, Claude plans it, a tool builds it and checks the result.

| Pack | What you make | Where |
|---|---|---|
| **Video** (23 skills) | Shorts, lyric edits, explainers, promos, thumbnails | [the list below](#game-videos) |
| **Blender Studio** (116 skills) | scenes, characters, animation, rigs, textures, 3D films, game exports | [blender-studio/](blender-studio/README.md) |
| **Unreal** (4 skills) | MCP setup, work in the live editor, new editor tools | [unreal/](unreal/README.md) |

## Made with it

<p>
<img src="results/blender-film.webp" width="200" alt="A short creepy film of a hallway made in Blender">
<img src="results/hero.webp" width="640" alt="Moving cover: short pieces of films made with the video skills">
</p>
<img src="results/blender-props.jpg" width="100%" alt="Three 3D props: a doughnut pistol, a lightning revolver and a trench knife">

With **rea-image**, put a reference's colours on your own render and get a `.cube` LUT with it. Before and after:

<img src="results/rea-image-grade.jpg" width="100%" alt="The same hallway before and after a warm grade">

## Set it up with one message

Copy this, paste it into Claude Code, done:

```
Set up Speefe's Skills for me from https://github.com/sebastiangoldschmidt13-boop/speefes-skills

1. Run: claude plugin marketplace add sebastiangoldschmidt13-boop/speefes-skills
2. Ask me which packs I want: video, Blender, Unreal. Then run for each one I pick:
   claude plugin install speefes-skills@speefes-skills
   claude plugin install speefes-blender-studio@speefes-skills
   claude plugin install speefes-unreal@speefes-skills
3. Check if Python 3.11 or newer and ffmpeg are installed (and Blender 5 for the Blender pack). Tell me what is missing and ask me before you install anything.
4. Read the README of the repository. Install the Python packages from its requirements.txt after I say yes.
5. Show me the list of skills with one line each and ask me what I want to make first.

Use the skills as they are. Their licence does not allow changed copies.
```

If this is useful, press **Star**: that is how other people find it. More is added here over time. [What you need](#what-you-need) is further down.

[All / commands](COMMANDS.md) · [Blender Studio](blender-studio/README.md) · [Unreal](unreal/README.md) · [Game videos](#game-videos) · [3D films](#3d-films) · [Music and lyric edits](#music-and-lyric-edits) · [Explainers and promos](#explainers-and-promos) · [Thumbnails and images](#thumbnails-and-images) · [Tools behind it](#tools-behind-it)

## Game videos

### [speefe-mc](skills/speefe-mc/SKILL.md)

Films a finished Minecraft Short in the real game, either a fact with its proof or a story that gets out of hand.

<img src="results/speefe-mc.webp" width="260" alt="Result of speefe-mc">

> Make a Minecraft Short about why slime blocks save you from a fall. Prove it in the game.

### [speefe-mc-predict](skills/speefe-mc-predict/SKILL.md)

Calculates where an arrow will fly, draws the line into the real game, then shoots and measures the miss.

<img src="results/speefe-mc-predict.jpg" width="560" alt="Result of speefe-mc-predict">

> Make a Minecraft Short where I draw the arrow's path before I shoot it.

### [speefe-rblx-explainer](skills/speefe-rblx-explainer/SKILL.md)

Films a finished Roblox Short in the real Roblox Studio: your own avatar with Roblox animations, crowds, props and effects, on stud maps with a working back end.

<img src="results/speefe-rblx-explainer.webp" width="260" alt="Result of speefe-rblx-explainer">

> Make a Roblox Short: does walk speed 32 really win the race?

### [game-beat-edit](skills/game-beat-edit/SKILL.md)

Cuts game clips to the kicks of a song, with speed ramps, 3D flights and block letters.

<img src="results/game-beat-edit.webp" width="260" alt="Result of game-beat-edit">

> Make a 25 second hardtekk edit from the Minecraft clips in this folder.

## 3D films

### [blender-build-film](skills/blender-build-film/SKILL.md)

Turns any 3D model into a timelapse: one cube, thousands of flying stones, then the finished place.

<img src="results/blender-build-film.webp" width="260" alt="Result of blender-build-film">

> Make a build timelapse from my model house.glb.

### [block-trailer-animation](skills/block-trailer-animation/SKILL.md)

Animates a small story in a soft-lit block world with its own characters and creatures.

<img src="results/block-trailer-animation.webp" width="260" alt="Result of block-trailer-animation">

> Make a 15 second block trailer about a miner who finds a small glowing friend.

### [block-world-song-film](skills/block-world-song-film/SKILL.md)

Films your own Minecraft world, builds and skin in Blender.

<img src="results/block-world-song-film.webp" width="260" alt="Result of block-world-song-film">

> Make a music video of my island world with my skin. The song is song.mp3.

## Music and lyric edits

### [pixel-lyric-video](skills/pixel-lyric-video/SKILL.md)

Draws a lyric or music video in chunky pixels that move in steps.

<img src="results/pixel-lyric-video.webp" width="260" alt="Result of pixel-lyric-video">

> Make a pixel lyric video for my song. The idea: five chains break one by one.

### [mixed-media-lyric](skills/mixed-media-lyric/SKILL.md)

Gives every line of a lyric video its own material: ink, torn paper, tiles, neon.

<img src="results/mixed-media-lyric.webp" width="260" alt="Result of mixed-media-lyric">

> Make a handmade lyric video from these six lines.

### [synthwave-lyric-edit](skills/synthwave-lyric-edit/SKILL.md)

Makes a neon 80s edit for a song or a game, with 3D props and chrome words.

<img src="results/synthwave-lyric-edit.webp" width="260" alt="Result of synthwave-lyric-edit">

> Make a synthwave hype edit for the free racing game SuperTuxKart.

## Explainers and promos

### [ui-depth-explainer](skills/ui-depth-explainer/SKILL.md)

Explains something with tilted cards, notes and short words on lit paper, no face needed.

<img src="results/ui-depth-explainer.webp" width="260" alt="Result of ui-depth-explainer">

> Explain in 30 seconds how to plan a week, with cards and a calm voice.

### [icon-type-explainer](skills/icon-type-explainer/SKILL.md)

Explains an idea with pixel icons and one word at a time.

<img src="results/icon-type-explainer.webp" width="260" alt="Result of icon-type-explainer">

> Make a short film about what makes people stop at a good idea.

### [matte-type-tutorial](skills/matte-type-tutorial/SKILL.md)

Puts the lesson behind your head while you talk to the camera.

<img src="results/matte-type-tutorial.webp" width="260" alt="Result of matte-type-tutorial">

> Here is talk.mp4. Put the three steps behind me and add captions.

### [saas-launch-film](skills/saas-launch-film/SKILL.md)

Launches an app or website: noise becomes a working prompt, a result and the logo.

<img src="results/saas-launch-film.webp" width="260" alt="Result of saas-launch-film">

> Make a launch film for my to-do app. There is no footage.

### [pixel-reveal-promo](skills/pixel-reveal-promo/SKILL.md)

Builds every picture of a promo from blocks and dots.

<img src="results/pixel-reveal-promo.webp" width="260" alt="Result of pixel-reveal-promo">

> Make a sharp 15 second promo for my template shop.

### [warm-brand-story](skills/warm-brand-story/SKILL.md)

Tells a calm brand story with cream paper, a sunlit 3D room and two cartoon eyes.

<img src="results/warm-brand-story.webp" width="260" alt="Result of warm-brand-story">

> Make a warm about-us film for my small design studio.

### [red-collage-reel](skills/red-collage-reel/SKILL.md)

Turns one statement into a moving red, black and grey poster.

<img src="results/red-collage-reel.webp" width="260" alt="Result of red-collage-reel">

> Make a Swiss style reel from the line "Repair it, do not replace it".

### [storyboard-breakdown](skills/storyboard-breakdown/SKILL.md)

Turns a finished video into a second one: pencil storyboard left, film right.

<img src="results/storyboard-breakdown.webp" width="260" alt="Result of storyboard-breakdown">

> Make a storyboard breakdown of final.mp4.

## Thumbnails and images

### [mc-thumbnail](skills/mc-thumbnail/SKILL.md)

Builds a Minecraft thumbnail from placed, lit and rendered blocks and figures, with layers you can edit.

<img src="results/mc-thumbnail.jpg" width="560" alt="Result of mc-thumbnail">

> Make a Minecraft thumbnail: my skin in front of a giant eye, words "IT WAITS".

### [rea-image](skills/rea-image/SKILL.md)

Takes a still picture apart: layers, light, colours, words, and how it was probably made. Grades your own picture to match a reference and writes a `.cube` LUT.

<img src="results/rea-image.jpg" width="560" alt="Result of rea-image">

> How was this thumbnail made, and how do I get that look with my own content?

## Tools behind it

### [video-style-studio](skills/video-style-studio/SKILL.md)

Picks the style for a job, makes the film with one command and compares it with a reference.

<img src="results/video-style-studio.webp" width="260" alt="Result of video-style-studio">

> I need a video for my band but I have no idea which style.

### [viral-video-script](skills/viral-video-script/SKILL.md)

Writes and checks the script of a short video: hook, beats, words, sound, ending.

<img src="results/viral-video-script.png" width="560" alt="Result of viral-video-script">

> Write a 30 second script about why we forget names.

### [motion-colour](skills/motion-colour/SKILL.md)

Plans colours per scene and checks contrast and flashes in the finished film.

<img src="results/motion-colour.png" width="560" alt="Result of motion-colour">

> Check final.mp4 for flashes and give me a palette for a night scene.

## Install

As a plugin, in a Claude Code session:

```
/plugin marketplace add sebastiangoldschmidt13-boop/speefes-skills
/plugin install speefes-skills@speefes-skills
```

The skills are then called `/speefes-skills:mc-thumbnail` and so on. Or just describe the video and Claude picks one.

By hand: download the repository and copy **all** folders inside `skills/` to `~/.claude/skills/`. Keep them side by side, they use each other's tools. Then the names are short: `/mc-thumbnail`.

"The owner" in the texts of the skills means you, the person whose video it is.

## What you need

| For | Install |
|---|---|
| Every skill | Claude Code, Python 3.11 or newer, [ffmpeg](https://ffmpeg.org) on the PATH |
| Drawing and checks | `pip install -r requirements.txt` |
| Sound made in code | a skill called `sound` with `scripts/dsp.py`. It is by someone else and **not in this pack**. Without it, use your own song (`--sound song.mp3`) or no sound (`--mute`) |
| 3D films, thumbnails, some 3D scenes | [Blender](https://www.blender.org) 5 and a graphics card |
| Films from the real Minecraft | Minecraft Java Edition and the [Scene Engine by Tenax](https://github.com/tenaxtime/claude-mc-shorts), installed from its author |
| Films from Roblox Studio | Roblox Studio with its own MCP server |
| Unreal pack | Unreal Engine with the Unreal MCP plugin, which Epic calls experimental. See [unreal/](unreal/README.md) |

Made and tested on Windows 11. Paths for macOS and Linux are in the tools, but nobody has tested them there.

Some skills name other skills that are not in this pack. They are optional: without one, skip that step.

<details><summary>Names of these skills</summary>

`animation-principles`, `beat-sync-editing`, `blender-pro-workflow`, `brand-guidelines`, `business-motion-film`, `color-motion`, `cut-mistakes`, `cut-silences`, `delivery-check`, `demo-video`, `explainer-video`, `founder-video`, `full-page-screenshot`, `hook-writer`, `human-grip`, `mc-explainer`, `minecraft-commands-scripting`, `minecraft-datapack`, `minecraft-modding`, `minecraft-particles`, `minecraft-redstone-builds`, `minecraft-shaderpack`, `minecraft-worldedit-ops`, `pacing-check`, `product-launch-motion`, `product-video`, `rbx-thumbnails`, `rea-video`, `remotion-captions`, `remove-background`, `roblox-luau`, `saas-motion-video`, `spritecook-generate-sprites`, `title-sequence-3d`, `video-colour-check`, `video-edit-master`, `video-qc-check`, `vox-explainer`

</details>

## Licence in plain words

- Free to install and use, also for videos you are paid for. The videos are yours, no credit needed.
- No changed versions, no uploading it again somewhere else, no claiming it as your own work.
- GitHub's own terms still let people view and fork a public repository on GitHub.
- Songs, clips, skins and worlds you put in keep their own rights.

This is a summary. What counts is the [LICENSE](LICENSE). Clips, games and other people's software: [CREDITS.md](CREDITS.md).
