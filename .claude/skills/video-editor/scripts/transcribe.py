#!/usr/bin/env python3
"""Transcribe a video/audio file to word-level timestamps + SRT (faster-whisper).

Usage:
  python3 transcribe.py input.mp4 [--model small] [--lang hi|en|...] [--translate] [--out prefix]

Writes <prefix>.words.json  {language, segments:[{start,end,text}], words:[{start,end,word}]}
       <prefix>.srt
"""
import argparse
import json
import os
import sys


def srt_time(t):
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input")
    ap.add_argument("--model", default="small",
                    help="tiny/base/small/medium/large-v3 (bigger = better, slower)")
    ap.add_argument("--lang", default=None, help="force language, e.g. en, hi. Default: auto")
    ap.add_argument("--translate", action="store_true", help="translate speech to English")
    ap.add_argument("--out", default=None, help="output prefix (default: input path without ext)")
    a = ap.parse_args()

    try:
        from faster_whisper import WhisperModel
    except ImportError:
        sys.exit("faster-whisper missing: pip install faster-whisper")

    prefix = a.out or os.path.splitext(a.input)[0]
    # Decode with ffmpeg ourselves (16 kHz mono float) - avoids PyAV version breakage.
    import numpy as np
    import subprocess
    pcm = subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-i", a.input,
                          "-vn", "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    audio = np.frombuffer(pcm, dtype=np.float32)
    model = WhisperModel(a.model, device="auto", compute_type="int8")
    segments, info = model.transcribe(
        audio,
        word_timestamps=True,
        language=a.lang,
        task="translate" if a.translate else "transcribe",
        vad_filter=True,
    )

    segs, words = [], []
    for s in segments:
        segs.append({"start": s.start, "end": s.end, "text": s.text.strip()})
        for w in s.words or []:
            txt = w.word.strip()
            if txt:
                words.append({"start": w.start, "end": w.end, "word": txt})
        print(f"[{s.start:7.2f} -> {s.end:7.2f}] {s.text.strip()}", file=sys.stderr)

    with open(prefix + ".words.json", "w", encoding="utf-8") as f:
        json.dump({"language": info.language, "segments": segs, "words": words},
                  f, ensure_ascii=False, indent=1)
    with open(prefix + ".srt", "w", encoding="utf-8") as f:
        for i, s in enumerate(segs, 1):
            f.write(f"{i}\n{srt_time(s['start'])} --> {srt_time(s['end'])}\n{s['text']}\n\n")
    print(prefix + ".words.json")
    print(prefix + ".srt")


if __name__ == "__main__":
    main()
