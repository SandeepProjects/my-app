#!/usr/bin/env python3
"""One command: raw talking-head clip -> finished vertical reel.

  raw.mp4 -> [reframe to 9:16] -> [cut pauses] -> transcribe -> captions burned in
          -> [background music, auto-ducked under voice] -> loudness normalized -> reel.mp4

Usage:
  python3 make_reel.py raw.mp4 reel.mp4 [--music bgm.mp3] [--music-volume 0.12]
         [--no-cut] [--reframe crop|blur|none] [--lang hi] [--model small]
         [--words 3] [--highlight FFD400] [--font Inter] [--upper] [--box]
Intermediate files go to <output>_work/ so any step can be redone by hand.
"""
import argparse
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def run(cmd):
    print("+", " ".join(cmd[:6]), "...", file=sys.stderr)
    subprocess.run(cmd, check=True)


def size(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height", "-of", "csv=p=0:s=x", path],
                         capture_output=True, text=True, check=True).stdout.strip()
    return tuple(int(x) for x in out.split("x")[:2])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input")
    ap.add_argument("output")
    ap.add_argument("--music")
    ap.add_argument("--music-volume", type=float, default=0.12)
    ap.add_argument("--no-cut", action="store_true")
    ap.add_argument("--reframe", default="auto", choices=["auto", "crop", "blur", "none"])
    ap.add_argument("--lang")
    ap.add_argument("--model", default="small")
    ap.add_argument("--words", default="3")
    ap.add_argument("--highlight", default="FFD400")
    ap.add_argument("--font", default="Inter")
    ap.add_argument("--upper", action="store_true")
    ap.add_argument("--box", action="store_true")
    a = ap.parse_args()

    work = os.path.splitext(a.output)[0] + "_work"
    os.makedirs(work, exist_ok=True)
    cur = a.input

    # 1. reframe to 1080x1920
    w, h = size(cur)
    mode = a.reframe
    if mode == "auto":
        mode = "none" if h > w else "blur"
    if mode != "none":
        nxt = os.path.join(work, "1_vertical.mp4")
        if mode == "crop":
            vf = ["-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1"]
        else:
            vf = ["-filter_complex",
                  "[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
                  "gblur=sigma=30,eq=brightness=-0.08[bg];[0:v]scale=1080:-2[fg];"
                  "[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1"]
        run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", cur, *vf,
             "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "copy", nxt])
        cur = nxt

    # 2. remove pauses
    if not a.no_cut:
        nxt = os.path.join(work, "2_cut.mp4")
        run([sys.executable, os.path.join(HERE, "cut_silence.py"), cur, nxt])
        cur = nxt

    # 3. transcribe (on the CUT video so timings match)
    words = os.path.join(work, "3_speech")
    cmd = [sys.executable, os.path.join(HERE, "transcribe.py"), cur, "--out", words, "--model", a.model]
    if a.lang:
        cmd += ["--lang", a.lang]
    run(cmd)

    # 4. captions
    nxt = os.path.join(work, "4_captioned.mp4")
    cmd = [sys.executable, os.path.join(HERE, "captions.py"), words + ".words.json", "--video", cur,
           "--burn", nxt, "--words", a.words, "--highlight", a.highlight, "--font", a.font,
           "--out", os.path.join(work, "captions.ass")]
    if a.upper:
        cmd.append("--upper")
    if a.box:
        cmd.append("--box")
    run(cmd)
    cur = nxt

    # 5. music (ducked under the voice) + loudness to -14 LUFS (Instagram/YouTube target)
    if a.music:
        af = ["-filter_complex",
              f"[1:a]volume={a.music_volume},aloop=loop=-1:size=2e9[m];"
              "[0:a]asplit=2[v][sc];[m][sc]sidechaincompress=threshold=0.03:ratio=6:attack=20:release=400[duck];"
              "[v][duck]amix=inputs=2:duration=first:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11[a]",
              "-map", "0:v", "-map", "[a]"]
        inputs = ["-i", cur, "-i", a.music]
    else:
        af = ["-af", "loudnorm=I=-14:TP=-1.5:LRA=11"]
        inputs = ["-i", cur]
    run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *inputs, *af,
         "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
         "-movflags", "+faststart", a.output])
    print(a.output)


if __name__ == "__main__":
    main()
