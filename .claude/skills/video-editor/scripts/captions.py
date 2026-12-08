#!/usr/bin/env python3
"""Make viral-style word-by-word captions (.ass) from transcribe.py output, optionally burn them in.

Usage:
  python3 captions.py clip.words.json --video clip.mp4 [--burn out.mp4] [options]

Style options:
  --words 3            words shown at once (1 = one big word at a time, 'Hormozi' style)
  --font "Inter"       any installed font family (fc-list to see them)
  --size 92            font size at 1080px width (auto-scaled to the video)
  --color FFFFFF       normal word color (hex RGB)
  --highlight FFD400   color of the word being spoken
  --box                draw a highlight box behind the active word instead of recoloring it
  --position bottom|middle|top
  --upper              ALL CAPS
  --no-pop             disable the small 'pop' scale animation on the active word
"""
import argparse
import json
import os
import subprocess


def probe_size(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream=width,height", "-of", "csv=p=0:s=x", path],
        capture_output=True, text=True, check=True).stdout.strip()
    w, h = out.split("x")[:2]
    return int(w), int(h)


def ass_color(hex_rgb, alpha="00"):
    h = hex_rgb.lstrip("#")
    r, g, b = h[0:2], h[2:4], h[4:6]
    return f"&H{alpha}{b}{g}{r}".upper()


def ass_time(t):
    cs = int(round(t * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def clean(w):
    return w.replace("{", "").replace("}", "").replace("\\", "")


def chunk_words(words, n, max_gap=0.6):
    """Group words into lines of <= n words, breaking on pauses and sentence ends."""
    chunks, cur = [], []
    for w in words:
        if cur and (len(cur) >= n or w["start"] - cur[-1]["end"] > max_gap
                    or cur[-1]["word"][-1:] in ".?!,"):
            chunks.append(cur)
            cur = []
        cur.append(w)
    if cur:
        chunks.append(cur)
    return chunks


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("words_json")
    ap.add_argument("--video", help="video to size captions to (and to burn into)")
    ap.add_argument("--burn", help="write a new video with captions burned in")
    ap.add_argument("--out", help="output .ass path")
    ap.add_argument("--words", type=int, default=3)
    ap.add_argument("--font", default="Inter")
    ap.add_argument("--size", type=int, default=92)
    ap.add_argument("--color", default="FFFFFF")
    ap.add_argument("--highlight", default="FFD400")
    ap.add_argument("--box", action="store_true")
    ap.add_argument("--position", default="bottom", choices=["bottom", "middle", "top"])
    ap.add_argument("--upper", action="store_true")
    ap.add_argument("--no-pop", action="store_true")
    a = ap.parse_args()

    data = json.load(open(a.words_json, encoding="utf-8"))
    words = data["words"] if isinstance(data, dict) else data
    W, H = probe_size(a.video) if a.video else (1080, 1920)
    scale = W / 1080
    size = round(a.size * scale)
    outline = max(2, round(6 * scale))
    margin_v = {"bottom": round(H * 0.22), "middle": 0, "top": round(H * 0.12)}[a.position]
    align = {"bottom": 2, "middle": 5, "top": 8}[a.position]

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{a.font},{size},{ass_color(a.color)},{ass_color(a.color)},&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,{outline},{max(1, outline // 2)},{align},{round(60*scale)},{round(60*scale)},{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    hl = ass_color(a.highlight)
    base = ass_color(a.color)
    lines = []
    chunks = chunk_words(words, a.words)
    for ci, chunk in enumerate(chunks):
        texts = [clean(w["word"]).upper() if a.upper else clean(w["word"]) for w in chunk]
        next_start = chunks[ci + 1][0]["start"] if ci + 1 < len(chunks) else float("inf")
        for i, w in enumerate(chunk):
            start = w["start"] if i else chunk[0]["start"]
            end = chunk[i + 1]["start"] if i + 1 < len(chunk) else min(w["end"] + 0.15, next_start)
            if end <= start:
                continue
            parts = []
            for j, t in enumerate(texts):
                if j == i:
                    pop = "" if a.no_pop else r"\t(0,70,\fscx112\fscy112)\t(70,150,\fscx100\fscy100)"
                    if a.box:
                        # opaque box behind the active word, dark text on it
                        tag = (r"{\bord" + str(round(14 * scale)) + r"\3c" + hl +
                               r"\1c&H00111111&\shad0" + pop + "}")
                        parts.append(tag + t + r"{\r}")
                    else:
                        parts.append(r"{\1c" + hl + pop + "}" + t + r"{\1c" + base + "}")
                else:
                    parts.append(t)
            lines.append(f"Dialogue: 0,{ass_time(start)},{ass_time(end)},Cap,,0,0,0,,{' '.join(parts)}")

    out = a.out or os.path.splitext(a.words_json.replace(".words", ""))[0] + ".ass"
    with open(out, "w", encoding="utf-8") as f:
        f.write(header + "\n".join(lines) + "\n")
    print(out)

    if a.burn:
        if not a.video:
            raise SystemExit("--burn needs --video")
        ass_path = os.path.abspath(out).replace("\\", "/").replace(":", r"\:").replace("'", r"\'")
        subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", a.video,
                        "-vf", f"ass='{ass_path}'", "-c:v", "libx264", "-crf", "18",
                        "-preset", "medium", "-pix_fmt", "yuv420p", "-c:a", "copy",
                        "-movflags", "+faststart", a.burn], check=True)
        print(a.burn)


if __name__ == "__main__":
    main()
