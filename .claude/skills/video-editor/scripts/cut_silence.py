#!/usr/bin/env python3
"""Jump-cut a talking-head video: remove pauses / dead air.

Usage:
  python3 cut_silence.py input.mp4 output.mp4 [--noise -35] [--min-silence 0.45] [--pad 0.12]

--noise        dB threshold below which audio counts as silence (raise to -30 for noisy rooms)
--min-silence  only pauses longer than this (seconds) are cut
--pad          seconds of breathing room kept around each spoken part (lower = snappier)
Also writes output.cuts.json with the kept [start, end] ranges of the source.
"""
import argparse
import json
import re
import subprocess
import sys


def duration(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
        capture_output=True, text=True, check=True).stdout
    return float(out.strip())


def detect_silence(path, noise, min_sil):
    r = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostats", "-i", path, "-af",
         f"silencedetect=noise={noise}dB:d={min_sil}", "-f", "null", "-"],
        capture_output=True, text=True)
    starts = [float(x) for x in re.findall(r"silence_start: (-?[\d.]+)", r.stderr)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", r.stderr)]
    return starts, ends


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input")
    ap.add_argument("output")
    ap.add_argument("--noise", type=float, default=-35)
    ap.add_argument("--min-silence", type=float, default=0.45)
    ap.add_argument("--pad", type=float, default=0.12)
    ap.add_argument("--crf", type=int, default=18)
    a = ap.parse_args()

    total = duration(a.input)
    starts, ends = detect_silence(a.input, a.noise, a.min_silence)
    if len(ends) < len(starts):          # file ends in silence
        ends.append(total)

    keep, cursor = [], 0.0
    for s, e in zip(starts, ends):
        seg_end = min(total, s + a.pad)
        if seg_end - cursor > 0.05:
            keep.append([round(cursor, 3), round(seg_end, 3)])
        cursor = max(0.0, e - a.pad)
    if total - cursor > 0.05:
        keep.append([round(cursor, 3), round(total, 3)])

    # merge overlaps created by padding
    merged = []
    for s, e in keep:
        if merged and s <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])

    if not merged:
        sys.exit("Everything was detected as silence - try a lower --noise (e.g. -45).")

    expr = "+".join(f"between(t,{s},{e})" for s, e in merged)
    kept = sum(e - s for s, e in merged)
    print(f"source {total:.1f}s -> {kept:.1f}s ({len(merged)} parts, removed {total - kept:.1f}s)",
          file=sys.stderr)

    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", a.input,
           "-vf", f"select='{expr}',setpts=N/FRAME_RATE/TB",
           "-af", f"aselect='{expr}',asetpts=N/SR/TB",
           "-c:v", "libx264", "-preset", "medium", "-crf", str(a.crf), "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", a.output]
    subprocess.run(cmd, check=True)
    with open(a.output.rsplit(".", 1)[0] + ".cuts.json", "w") as f:
        json.dump(merged, f)
    print(a.output)


if __name__ == "__main__":
    main()
