---
name: video-editor
description: Edit videos and make Instagram reels / YouTube Shorts without a human editor. Use when the user wants to cut, trim, jump-cut or remove pauses from a clip, add viral word-by-word captions or subtitles, turn horizontal video vertical (9:16), add background music, make motion graphics, title cards, lower thirds or animated stats, or go from a raw talking-head recording to a finished reel. Works with FFmpeg, faster-whisper and HTML-to-video rendering.
---

# Video editor

Everything here runs locally and costs nothing: **FFmpeg** (cutting, audio, encoding),
**faster-whisper** (speech to text with word timings) and **HTML/CSS animations rendered to
video** with headless Chromium (motion graphics). Scripts are in `scripts/`, motion templates in
`templates/` (paths below are relative to this skill folder).

## Setup (once per machine)
```bash
ffmpeg -version            # needed. mac: brew install ffmpeg | linux: apt install ffmpeg
pip install faster-whisper # captions. First run downloads the model from huggingface.co
node -e "require('playwright')" || npm i -g playwright && npx playwright install chromium  # motion graphics only
```

## Workflow: how to work with the user
Treat it like a real editor would: **storyboard → approve → render → review**.
1. **Ask for or inspect the footage**: `ffprobe -v error -show_entries format=duration:stream=width,height,r_frame_rate -of compact in.mp4`.
2. **Write a short storyboard** (hook 0-3s, body beats, CTA, which graphics go where, caption
   style, music) and get a yes before rendering anything slow.
3. **Render**, then **check your own output**: pull frames with
   `ffmpeg -ss 2 -i out.mp4 -frames:v 1 check.png` and look at them before reporting done.
4. Keep intermediates (`*_work/`) so a single change doesn't redo everything.

## 1. One command: raw clip to finished reel
```bash
python3 scripts/make_reel.py raw.mp4 reel.mp4 [--music bgm.mp3] [--lang hi] [--upper] [--box]
```
Does: reframe to 1080x1920 (blurred background for landscape; `--reframe crop` to fill) →
cut pauses → transcribe → burn word-by-word captions → duck music under voice → normalize
loudness to -14 LUFS (Instagram/YouTube level). Each step is also a script you can run alone:

| Step | Command |
|---|---|
| Remove pauses / dead air | `python3 scripts/cut_silence.py in.mp4 out.mp4 [--noise -35] [--min-silence 0.45] [--pad 0.12]` |
| Transcribe (word timings + .srt) | `python3 scripts/transcribe.py in.mp4 [--model small] [--lang hi] [--translate]` |
| Viral captions (.ass) + burn in | `python3 scripts/captions.py in.words.json --video in.mp4 --burn out.mp4 [--words 3] [--highlight FFD400] [--box] [--upper] [--position middle] [--font "Inter"]` |
| Motion graphic from HTML | `node scripts/render_html.js page.html out.mp4 [--duration 4] [--fps 30] [--transparent]` |

Tips: cut silence **before** transcribing so caption timing matches. Hindi/Hinglish: `--lang hi`
(Devanagari) or `--translate` (English captions). Bigger `--model` (medium, large-v3) = better
accuracy for accents, slower. `--words 1` = one big word at a time.
To fix a mis-heard word, edit the `.words.json` and re-run `captions.py`, no re-transcribe needed.

## 2. Motion graphics: one HTML file per graphic
Write a 1080x1920 HTML page animated with **CSS keyframes** (anything with `animation:`), and/or
define `window.renderFrame = t => {...}` for JS-driven parts (counters, charts, canvas, GSAP via
`tl.seek(t)`). `render_html.js` pauses time and scrubs to every frame exactly, so output never
stutters. Put `<meta name="duration" content="4">` in the page.

Templates to copy and edit:
- `templates/hook-title.html`: kinetic opening title (staggered word rise, accent bar, exit)
- `templates/stat-counter.html`: counting number + growing line chart (uses `renderFrame`)
- `templates/lower-third.html`: transparent name tag; render with `--transparent` to `.webm`

Design rules that make it look professional: one accent color plus neutrals; huge bold type
(120-160px headlines on 1080 width); keep text inside the safe area (90px sides, and avoid the
bottom ~400px and top ~250px where Instagram UI sits); ease-out curves like
`cubic-bezier(.16,1,.3,1)` for entrances; stagger items by 80-120ms; every element enters,
holds, then exits; never use the default `ease`/linear for motion.

### Pro edit, not a slideshow (default for promo / portfolio / launch videos)
A slideshow is: still layouts, elements fade in then sit, the same cut every time, no depth,
nothing *used*. Do this instead:
- **One continuous camera.** Put every section on a single page as panels in a 3D world
  (`perspective` on a container, `transform-style: preserve-3d`), and drive a keyframed camera
  in `renderFrame(t)`: `translateZ(P-d) rotateZ(rz) rotateX(rx) rotateY(ry) translate3d(-x,-y,-z)`.
  Never let the camera stop: slow push-in / 3-6° orbit during holds.
- **Speed-ramped moves:** transitions use strong ease-in-out (quintic) so the middle is fast and
  arrivals are soft; add a few degrees of roll mid-move (`sin(πu)`); big reveals use expo-out.
- **Transitions that mean something:** zoom *through* a screen into the next shot (cut hidden at
  peak speed), whip pans, pull back to reveal everything, swoop into the CTA. Vary them.
- **Real UI in motion:** full-page screenshots (`page.screenshot({fullPage:true})`, scroll the
  page first so lazy images load) inside browser/phone frames, scrolled with easing; a cursor
  that moves on an arc and *clicks* real buttons (press-scale + ripple + click sound).
- **Kinetic type synced to the voice:** get word times with `transcribe.py` on each VO line,
  then reveal each word at its spoken time (mask-rise), punch-scale the key words, type URLs.
- **Depth:** foreground cards in front of screens (translateZ), parallax particles, a background
  grid that moves slower than the world, vignette, subtle grain (`noise=alls=5:allf=t+u`).
- **Motion blur:** `--motion-blur 4` (define `window.needsBlur(t)` from camera speed so still
  frames render once). Split long renders: `--from/--to` in 4 parallel processes, join with concat.
- **Cut on the beat:** pick a BPM (e.g. 110), snap section starts to beat multiples, start drums
  where the energy starts, drop them for one breath before the big reveal.
- **Sound design per event:** whoosh shaped to each camera move (filtered noise, envelope at peak
  speed), thump on the zoom-through cut, clicks, typing ticks, soft pops on chips, riser + impact
  into the CTA, music ducked ~10 dB under the voice, loudness -14 LUFS.
- **Check frames mid-move**, not only at rest (probe ~16 times across the timeline).

## 3. FFmpeg recipes (copy-paste)
```bash
# Trim (re-encode for exact cuts)
ffmpeg -ss 00:00:05 -to 00:00:20 -i in.mp4 -c:v libx264 -crf 18 -c:a aac out.mp4
# Join clips (same size/codec)
printf "file '%s'\n" a.mp4 b.mp4 c.mp4 > list.txt && ffmpeg -f concat -safe 0 -i list.txt -c copy out.mp4
# Join clips that differ: normalize each first
ffmpeg -i x.mp4 -vf "scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2,fps=30" -c:v libx264 -crf 18 -c:a aac -ar 48000 x_n.mp4
# Landscape -> vertical with blurred background
ffmpeg -i in.mp4 -filter_complex "[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,gblur=sigma=30[bg];[0:v]scale=1080:-2[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1" -c:a copy out.mp4
# Put a rendered graphic BEFORE the clip (hook card + talking head)
ffmpeg -i hook.mp4 -i clip.mp4 -f lavfi -t 4 -i anullsrc=r=48000:cl=stereo -filter_complex "[0:v]scale=1080:1920,setsar=1,fps=30[h];[1:v]scale=1080:1920,setsar=1,fps=30[c];[1:a]aresample=48000[ca];[h][2:a][c][ca]concat=n=2:v=1:a=1[v][a]" -map "[v]" -map "[a]" out.mp4
# Overlay a transparent graphic from second 2 to 7
ffmpeg -i clip.mp4 -c:v libvpx-vp9 -i lt.webm -filter_complex "[1]setpts=PTS+2/TB[g];[0][g]overlay=0:0:enable='between(t,2,7)'" -c:a copy out.mp4
# Punch-in zoom (subtle 1.0 -> 1.08 over the clip) for energy on static talking heads
ffmpeg -i in.mp4 -vf "zoompan=z='min(1+on/900,1.08)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s=1080x1920:fps=30" -c:a copy out.mp4
# Speed up 1.25x
ffmpeg -i in.mp4 -filter_complex "[0:v]setpts=PTS/1.25[v];[0:a]atempo=1.25[a]" -map "[v]" -map "[a]" out.mp4
# Color pop (contrast + saturation)
ffmpeg -i in.mp4 -vf "eq=contrast=1.08:saturation=1.2,unsharp=5:5:0.6" -c:a copy out.mp4
# Clean up voice (remove hum/hiss) then loudness
ffmpeg -i in.mp4 -af "highpass=f=80,afftdn=nf=-25,loudnorm=I=-14:TP=-1.5" -c:v copy out.mp4
# Thumbnail/cover frame
ffmpeg -ss 3 -i in.mp4 -frames:v 1 -q:v 2 cover.jpg
# Export settings for Instagram/Shorts: 1080x1920, 30fps, H.264, AAC 48k, -movflags +faststart
```

## Rules
- Only download or reuse footage and music the user owns or has rights to.
- Never overwrite the user's original file; write new outputs.
- Report what you changed (e.g. "cut 2m10s to 48s, removed 37 pauses") and show a frame or two.
