"""ORBIT Forge — 10th-Std-Friendly Plain-English Clear Product Demo Renderer.

Produces:
  - `orbit_forge_demo_final.mp4` (workspace root)
  - `orbit_forge_launch_film.mp4` (workspace root)
  - `submission/launch-film/final/orbit_forge_demo_final.mp4`
  - `submission/launch-film/final/thumbnail_clear.png`
"""
from __future__ import annotations

import json
import math
import shutil
import subprocess
import time
import wave
from pathlib import Path

import numpy as np
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[3]
FILM_DIR = ROOT / "submission" / "launch-film"
COMP_HTML = FILM_DIR / "compositions" / "demo_clear.html"
AUDIO_DIR = FILM_DIR / "audio_clear"
SUB_DIR = FILM_DIR / "subtitles"
RENDER_DIR = FILM_DIR / "renders"
FINAL_DIR = FILM_DIR / "final"

OUT_MP4 = FINAL_DIR / "orbit_forge_demo_final.mp4"
ROOT_DEMO = ROOT / "orbit_forge_demo_final.mp4"
ROOT_FILM = ROOT / "orbit_forge_launch_film.mp4"
THUMB_PNG = FINAL_DIR / "thumbnail_clear.png"
SRT_PATH = SUB_DIR / "subtitles_clear.srt"

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
FFPROBE = shutil.which("ffprobe") or "ffprobe"
EDGE_TTS = shutil.which("edge-tts") or r"C:\Users\Dharshini\AppData\Local\Programs\Python\Python313\Scripts\edge-tts.EXE"
VOICE = "en-US-AndrewNeural"

SCENE_SCRIPTS: list[tuple[str, str, float]] = [
    (
        "c01_story",
        "Imagine asking three different AI assistants to fix a bug in your coding project. They all write code fast and say Done! But how do you know whose code actually works without breaking the rest of your app?",
        2.0,
    ),
    (
        "c02_why_guess",
        "Picking the cheapest AI often backfires. When a cheaper model fails half the time, retries cost more. What matters is the lowest cost per working answer.",
        2.0,
    ),
    (
        "c03_how",
        "Meet ORBIT Forge. Think of it like a science lab and smart project manager for AI coders. It works in three simple steps: create real coding tests, grade every AI fairly, and plan your budget.",
        2.0,
    ),
    (
        "c04_step1",
        "First, ORBIT reads a real open-source Python library called Click, used by millions of developers. It automatically creates four verified coding challenges with clear rules, answer keys, and automatic tests.",
        2.0,
    ),
    (
        "c05_step2",
        "Next, every AI is graded inside a locked, offline Docker box, like an exam hall with no internet and no peeking. To pass, its code must solve the new task and pass all two thousand six hundred twenty eight existing tests.",
        2.2,
    ),
    (
        "c06_scoreboard",
        "We ran twenty real tests on Gemini and Groq models with zero fake numbers. Gemini 2.5 Flash solved the most tasks at the lowest cost: just a quarter of a cent per working fix.",
        2.0,
    ),
    (
        "c07_step3",
        "Finally, give ORBIT a real project and a strict budget, like five thousand rupees for seven days. It picks the best AI team for each task and offers three clear plans — Saver, Balanced, and Top Quality — so you never overspend.",
        2.4,
    ),
    (
        "c08_finale",
        "ORBIT Forge. Stop guessing which AI writes good code. Test it, prove it, and stay on budget.",
        2.8,
    ),
]


def _run(cmd: list[str]) -> str:
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"Command failed ({res.returncode}): {' '.join(cmd)}\n{res.stderr[-1200:]}")
    return res.stdout


def _probe_dur(path: Path) -> float:
    return max(0.5, float(_run([
        FFPROBE, "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(path),
    ]).strip()))


def _fmt_srt(sec: float) -> str:
    ms = int(round(max(0.0, sec) * 1000))
    h, r = divmod(ms, 3600_000)
    m, r = divmod(r, 60_000)
    s, ms_rem = divmod(r, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms_rem:03d}"


def build_voiceover_and_srt() -> tuple[list[float], Path, float]:
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    SUB_DIR.mkdir(parents=True, exist_ok=True)
    durs: list[float] = []
    wavs: list[Path] = []
    srt_lines: list[str] = []
    cue = 1
    cursor = 0.0

    for key, text, pad_sec in SCENE_SCRIPTS:
        mp3 = AUDIO_DIR / f"vo_{key}.mp3"
        if not mp3.exists():
            _run([EDGE_TTS, "--voice", VOICE, "--rate=-2%", "--text", text, "--write-media", str(mp3)])
        raw_d = _probe_dur(mp3)
        lead = 0.7
        scene_dur = round(lead + raw_d + pad_sec, 3)
        wav = AUDIO_DIR / f"vo_{key}.wav"
        _run([
            FFMPEG, "-y", "-i", str(mp3),
            "-af", f"adelay={int(lead*1000)}|{int(lead*1000)},apad=pad_dur={pad_sec},atrim=0:{scene_dur}",
            "-ar", "44100", "-ac", "2", str(wav),
        ])
        durs.append(scene_dur)
        wavs.append(wav)

        # Keep captions super clean: short 1-to-2 line chunks (<= 66 chars per line)
        sents = [s.strip() for s in text.replace("? ", "?|").replace("! ", "!|").replace(". ", ".|").split("|") if s.strip()]
        tot_chars = sum(len(s) for s in sents) or 1
        t_pos = cursor + lead
        for idx, s in enumerate(sents):
            seg = max(1.2, raw_d * (len(s) / tot_chars))
            t_end = min(cursor + lead + raw_d, t_pos + seg) if idx < len(sents) - 1 else cursor + lead + raw_d
            if len(s) > 68:
                words = s.split()
                mid = len(words) // 2
                s = " ".join(words[:mid]) + "\n" + " ".join(words[mid:])
            srt_lines.append(f"{cue}\n{_fmt_srt(t_pos)} --> {_fmt_srt(t_end)}\n{s}\n")
            cue += 1
            t_pos = t_end

        cursor += scene_dur
        print(f"[VO] {key}: {scene_dur:.2f}s")

    SRT_PATH.write_text("\n".join(srt_lines), encoding="utf-8")
    lst = AUDIO_DIR / "vo_concat.txt"
    lst.write_text("\n".join(f"file '{w.as_posix()}'" for w in wavs) + "\n", encoding="utf-8")
    merged_vo = AUDIO_DIR / "voiceover_clear.wav"
    _run([FFMPEG, "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(merged_vo)])
    return durs, merged_vo, cursor


def synthesize_score(durs: list[float], total_dur: float) -> Path:
    sr = 44100
    n = int(sr * (total_dur + 1.5))
    t = np.linspace(0, total_dur + 1.5, n, endpoint=False)
    sig = np.zeros(n, dtype=np.float64)
    chords = [
        [130.81, 196.00, 261.63, 329.63],
        [98.00, 196.00, 246.94, 293.66],
        [110.00, 164.81, 220.00, 261.63],
        [87.31, 174.61, 220.00, 261.63],
    ]
    clen = 6.0
    for ci in range(int(math.ceil((total_dur + 1.5) / clen))):
        s0, s1 = ci * clen, min(total_dur + 1.5, (ci + 1) * clen)
        i0, i1 = int(s0 * sr), int(s1 * sr)
        if i1 <= i0:
            continue
        st = t[i0:i1] - s0
        env = np.sin(np.pi * np.clip(st / clen, 0.0, 1.0)) ** 0.7
        pad = sum(0.15 * np.sin(2.0 * np.pi * f * st) for f in chords[ci % len(chords)])
        sig[i0:i1] += pad * env

    fi, fo = min(n, int(1.5 * sr)), min(n, int(2.5 * sr))
    sig[:fi] *= np.linspace(0.0, 1.0, fi)
    sig[-fo:] *= np.linspace(1.0, 0.0, fo)
    peak = np.max(np.abs(sig)) or 1.0
    pcm = np.int16((sig / peak) * 32767 * 0.36)
    out_wav = AUDIO_DIR / "score_clear.wav"
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(sr); wf.writeframes(pcm.tobytes())
    return out_wav


def record_motion(durs: list[float], total_dur: float) -> Path:
    RENDER_DIR.mkdir(parents=True, exist_ok=True)
    FINAL_DIR.mkdir(parents=True, exist_ok=True)
    tmp_dir = RENDER_DIR / "_tmp_clear"
    if tmp_dir.exists():
        shutil.rmtree(tmp_dir)
    tmp_dir.mkdir(parents=True, exist_ok=True)
    durs_str = ",".join(f"{d:.3f}" for d in durs)
    file_url = COMP_HTML.resolve().as_uri()

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, channel="chrome")
        try:
            tctx = browser.new_context(viewport={"width": 1920, "height": 1080})
            tp = tctx.new_page()
            hero_t = durs[0] + durs[1] + 4.5
            tp.goto(f"{file_url}?durs={durs_str}&t={hero_t:.2f}", wait_until="load")
            time.sleep(0.4)
            tp.screenshot(path=str(THUMB_PNG))
            tctx.close()

            ctx = browser.new_context(
                viewport={"width": 1920, "height": 1080},
                record_video_dir=str(tmp_dir),
                record_video_size={"width": 1920, "height": 1080},
            )
            page = ctx.new_page()
            page.goto(f"{file_url}?durs={durs_str}&autoplay=1", wait_until="load")
            time.sleep(total_dur + 1.0)
            vid = page.video
            ctx.close()
            raw = Path(vid.path())
            final_webm = RENDER_DIR / "motion_clear.webm"
            if final_webm.exists():
                final_webm.unlink()
            shutil.move(str(raw), str(final_webm))
            shutil.rmtree(tmp_dir, ignore_errors=True)
            return final_webm
        finally:
            browser.close()


def main() -> None:
    durs, vo_wav, total_dur = build_voiceover_and_srt()
    score_wav = synthesize_score(durs, total_dur)
    motion_webm = record_motion(durs, total_dur)

    mixed_m4a = AUDIO_DIR / "mix_clear.m4a"
    _run([
        FFMPEG, "-y", "-i", str(vo_wav), "-i", str(score_wav),
        "-filter_complex",
        "[0:a]loudnorm=I=-16:TP=-1.5:LRA=11[vo];[1:a]volume=0.18[sc];[vo][sc]amix=inputs=2:duration=first:dropout_transition=2[outa]",
        "-map", "[outa]", "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2", str(mixed_m4a),
    ])

    _run([
        FFMPEG, "-y", "-i", str(motion_webm), "-i", str(mixed_m4a), "-i", str(SRT_PATH),
        "-t", f"{total_dur:.3f}",
        "-vf", (
            "scale=1920:1080:force_original_aspect_ratio=decrease,"
            "pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=#FAF9F6,fps=30,"
            "subtitles='submission/launch-film/subtitles/subtitles_clear.srt':"
            "force_style='FontName=Segoe UI,FontSize=10,Bold=1,PrimaryColour=&H002A170F,"
            "OutlineColour=&H00F6F9FA,BackColour=&H00000000,BorderStyle=1,Outline=2.5,Shadow=0,MarginV=16,MarginL=130,MarginR=130,Alignment=2'"
        ),
        "-map", "0:v:0", "-map", "1:a:0", "-map", "2:s:0",
        "-c:v", "libx264", "-profile:v", "high", "-level", "4.1",
        "-pix_fmt", "yuv420p", "-r", "30", "-preset", "medium", "-crf", "18",
        "-c:a", "copy", "-c:s", "mov_text", "-metadata:s:s:0", "language=eng",
        "-movflags", "+faststart", str(OUT_MP4),
    ])
    shutil.copy2(OUT_MP4, ROOT_DEMO)
    shutil.copy2(OUT_MP4, ROOT_FILM)

    probe = json.loads(_run([FFPROBE, "-v", "error", "-show_format", "-show_streams", "-of", "json", str(OUT_MP4)]))
    print("=" * 72)
    print(f"CLEAR DEMO READY: {OUT_MP4}")
    print(f"ROOT COPIES:      {ROOT_DEMO} & {ROOT_FILM}")
    print(f"DURATION:         {float(probe['format']['duration']):.2f}s | SIZE: {OUT_MP4.stat().st_size / (1024*1024):.2f} MB")
    print("=" * 72)


if __name__ == "__main__":
    main()
