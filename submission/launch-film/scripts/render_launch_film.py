"""ORBIT Forge — Cinematic Pure Motion-Graphics Product Launch Film Renderer.

Produces `submission/launch-film/final/orbit_forge_launch_film.mp4` (and root
`orbit_forge_launch_film.mp4`) + `final/thumbnail.png` + `subtitles/subtitles.srt`
from the editable HTML5/SVG/JS motion composition `compositions/launch_film.html`.

Regenerate command:
    .venv\\Scripts\\python.exe submission\\launch-film\\scripts\\render_launch_film.py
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
COMP_HTML = FILM_DIR / "compositions" / "launch_film.html"
AUDIO_DIR = FILM_DIR / "audio"
SUB_DIR = FILM_DIR / "subtitles"
RENDER_DIR = FILM_DIR / "renders"
FINAL_DIR = FILM_DIR / "final"
ASSETS_DIR = FILM_DIR / "assets"

OUT_MP4 = FINAL_DIR / "orbit_forge_launch_film.mp4"
ROOT_MP4 = ROOT / "orbit_forge_launch_film.mp4"
THUMB_PNG = FINAL_DIR / "thumbnail.png"
SRT_PATH = SUB_DIR / "subtitles.srt"

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
FFPROBE = shutil.which("ffprobe") or "ffprobe"
EDGE_TTS = shutil.which("edge-tts") or r"C:\Users\Dharshini\AppData\Local\Programs\Python\Python313\Scripts\edge-tts.EXE"
VOICE = "en-US-AndrewNeural"

SCENE_SCRIPTS: list[tuple[str, str, float]] = [
    (
        "s01_hook",
        "AI coding models are changing software development. But generating code is only part of the problem. What matters is whether that code actually works.",
        2.2,
    ),
    (
        "s02_problem",
        "Choosing a model based on price or generic benchmarks doesn't tell us which one will successfully solve a real engineering task.",
        2.2,
    ),
    (
        "s03_introduce",
        "Introducing ORBIT Forge. An engineering intelligence platform designed to evaluate AI capabilities against real software tasks and optimize the cost of verified engineering outcomes.",
        2.2,
    ),
    (
        "s04_factory",
        "ORBIT starts with real repositories. It analyzes their structure and generates realistic engineering tasks, complete with requirements, reference solutions and executable tests.",
        2.4,
    ),
    (
        "s05_harbor",
        "Every task is independently evaluated. Verified tasks are packaged for standardized containerized execution through Harbor.",
        2.4,
    ),
    (
        "s06_models",
        "ORBIT measures what models actually achieve, tracking reliability, execution time and cost across different engineering tasks.",
        2.4,
    ),
    (
        "s07_outcome",
        "Instead of choosing a model for every prompt, ORBIT plans around the entire engineering outcome. It decomposes projects, allocates budgets using measured model performance and adapts as execution progresses.",
        2.8,
    ),
    (
        "s08_reveal",
        "ORBIT Forge. From AI capability to verified engineering outcomes.",
        3.2,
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
        # Lead-in 0.8s + narration + tail padding for cinematic visual breathing room
        lead = 0.8
        scene_dur = round(lead + raw_d + pad_sec, 3)
        wav = AUDIO_DIR / f"vo_{key}.wav"
        _run([
            FFMPEG, "-y", "-i", str(mp3),
            "-af", f"adelay={int(lead*1000)}|{int(lead*1000)},apad=pad_dur={pad_sec},atrim=0:{scene_dur}",
            "-ar", "44100", "-ac", "2", str(wav),
        ])
        durs.append(scene_dur)
        wavs.append(wav)

        # Synchronize sentence cues cleanly inside [cursor+lead, cursor+lead+raw_d]
        sents = [s.strip() for s in text.split(". ") if s.strip()]
        tot_chars = sum(len(s) for s in sents) or 1
        t_pos = cursor + lead
        for idx, s in enumerate(sents):
            if not s.endswith((".", "?", "!")):
                s += "."
            seg = max(1.2, raw_d * (len(s) / tot_chars))
            t_end = min(cursor + lead + raw_d, t_pos + seg) if idx < len(sents) - 1 else cursor + lead + raw_d
            words = s.split()
            if len(s) > 72:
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
    merged_vo = AUDIO_DIR / "voiceover_full.wav"
    _run([FFMPEG, "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(merged_vo)])
    return durs, merged_vo, cursor


def synthesize_cinematic_score_and_sfx(durs: list[float], total_dur: float) -> Path:
    """Original minimal electronic/cinematic instrumental + crisp UI interaction & transition SFX."""
    sr = 44100
    n = int(sr * (total_dur + 1.5))
    t = np.linspace(0, total_dur + 1.5, n, endpoint=False)
    sig = np.zeros(n, dtype=np.float64)

    # Gradual minimal harmonic build (Cadd9 -> G6 -> Am9 -> Fmaj7)
    chords = [
        [130.81, 196.00, 261.63, 293.66, 329.63],
        [98.00, 196.00, 246.94, 293.66, 329.63],
        [110.00, 164.81, 220.00, 261.63, 329.63],
        [87.31, 174.61, 220.00, 261.63, 329.63],
    ]
    chord_len = 6.0
    for ci in range(int(math.ceil((total_dur + 1.5) / chord_len))):
        s0, s1 = ci * chord_len, min(total_dur + 1.5, (ci + 1) * chord_len)
        i0, i1 = int(s0 * sr), int(s1 * sr)
        if i1 <= i0:
            continue
        st = t[i0:i1] - s0
        env = np.sin(np.pi * np.clip(st / chord_len, 0.0, 1.0)) ** 0.65
        # Gradual build across the film, easing back cleanly for closing
        arc = 0.55 + 0.45 * np.sin(np.pi * np.clip((s0 + chord_len * 0.5) / total_dur, 0.0, 1.0))
        pad = np.zeros(i1 - i0)
        for f in chords[ci % len(chords)]:
            pad += 0.14 * np.sin(2.0 * np.pi * f * st) + 0.03 * np.sin(4.0 * np.pi * f * st)
        # Subtle clean rhythmic pulse (eighth-note minimal electronic pulse)
        pulse = 0.82 + 0.18 * (0.5 + 0.5 * np.sin(2.0 * np.pi * 1.6 * st))
        sig[i0:i1] += pad * env * arc * pulse

    # Precise low-frequency scene-transition impacts & UI tactile accents at every scene boundary
    acc = 0.0
    for si, d in enumerate(durs):
        # Soft sub-bass impact at scene start (65Hz -> 42Hz glide, 0.28s)
        i0 = int(acc * sr)
        imp_n = int(0.30 * sr)
        if i0 + imp_n < n:
            it = np.linspace(0, 0.30, imp_n, endpoint=False)
            freq = 68.0 - 28.0 * (it / 0.30)
            imp = 0.28 * np.sin(2.0 * np.pi * freq * it) * np.exp(-it * 11.0)
            sig[i0 : i0 + imp_n] += imp

        # Crisp UI interaction click accents during scenes 3..7
        if 2 <= si <= 6:
            for offset in (1.2, 2.4, 3.6):
                c0 = int((acc + offset) * sr)
                cn = int(0.045 * sr)
                if c0 + cn < n:
                    ct = np.linspace(0, 0.045, cn, endpoint=False)
                    click = 0.10 * np.sin(2.0 * np.pi * 1480.0 * ct) * np.exp(-ct * 75.0)
                    sig[c0 : c0 + cn] += click
        acc += d

    # Smooth fade-in and fade-out
    fi, fo = min(n, int(1.5 * sr)), min(n, int(2.8 * sr))
    sig[:fi] *= np.linspace(0.0, 1.0, fi)
    sig[-fo:] *= np.linspace(1.0, 0.0, fo)

    peak = np.max(np.abs(sig)) or 1.0
    pcm = np.int16((sig / peak) * 32767 * 0.42)
    out_wav = AUDIO_DIR / "cinematic_score_sfx.wav"
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    print(f"[SCORE+SFX] Synthesized {total_dur:.1f}s original score + UI SFX -> {out_wav.name}")
    return out_wav


def record_motion_composition(durs: list[float], total_dur: float) -> Path:
    RENDER_DIR.mkdir(parents=True, exist_ok=True)
    FINAL_DIR.mkdir(parents=True, exist_ok=True)
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    tmp_dir = RENDER_DIR / "_tmp_rec"
    if tmp_dir.exists():
        shutil.rmtree(tmp_dir)
    tmp_dir.mkdir(parents=True, exist_ok=True)

    durs_str = ",".join(f"{d:.3f}" for d in durs)
    file_url = COMP_HTML.resolve().as_uri()

    with sync_playwright() as p:
        browser = None
        for ch in ("chrome", "msedge"):
            try:
                browser = p.chromium.launch(headless=True, channel=ch)
                break
            except Exception:
                pass
        if browser is None:
            browser = p.chromium.launch(headless=True)

        try:
            # 1. Capture crisp 1920x1080 hero thumbnail/poster at Scene 3 (ORBIT Forge architecture reveal)
            thumb_ctx = browser.new_context(viewport={"width": 1920, "height": 1080})
            thumb_page = thumb_ctx.new_page()
            hero_t = durs[0] + durs[1] + 5.0
            thumb_page.goto(f"{file_url}?durs={durs_str}&t={hero_t:.2f}", wait_until="load")
            time.sleep(0.4)
            thumb_page.screenshot(path=str(THUMB_PNG))
            thumb_ctx.close()
            print(f"[THUMBNAIL] Captured hero poster -> {THUMB_PNG}")

            # 2. Record smooth real-time 1920x1080 motion graphics playback
            ctx = browser.new_context(
                viewport={"width": 1920, "height": 1080},
                record_video_dir=str(tmp_dir),
                record_video_size={"width": 1920, "height": 1080},
            )
            page = ctx.new_page()
            page.goto(f"{file_url}?durs={durs_str}&autoplay=1", wait_until="load")
            time.sleep(total_dur + 1.0)
            video = page.video
            ctx.close()
            raw_webm = Path(video.path())
            final_webm = RENDER_DIR / "motion_master.webm"
            if final_webm.exists():
                final_webm.unlink()
            shutil.move(str(raw_webm), str(final_webm))
            shutil.rmtree(tmp_dir, ignore_errors=True)
            print(f"[MOTION] Recorded 1920x1080 motion master ({final_webm.stat().st_size // 1024} KB)")
            return final_webm
        finally:
            browser.close()


def main() -> None:
    durs, vo_wav, total_dur = build_voiceover_and_srt()
    score_wav = synthesize_cinematic_score_and_sfx(durs, total_dur)
    motion_webm = record_motion_composition(durs, total_dur)

    # Mix voiceover (loudnorm -16 LUFS) + cinematic score & UI SFX cleanly underneath
    mixed_m4a = AUDIO_DIR / "launch_film_mix.m4a"
    _run([
        FFMPEG, "-y",
        "-i", str(vo_wav),
        "-i", str(score_wav),
        "-filter_complex",
        "[0:a]loudnorm=I=-16:TP=-1.5:LRA=11[vo];[1:a]volume=0.22[sc];[vo][sc]amix=inputs=2:duration=first:dropout_transition=2[outa]",
        "-map", "[outa]",
        "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
        str(mixed_m4a),
    ])

    # Final H.264 1920x1080 30fps MP4 with crisp light-theme readable captions + soft mov_text track
    _run([
        FFMPEG, "-y",
        "-i", str(motion_webm),
        "-i", str(mixed_m4a),
        "-i", str(SRT_PATH),
        "-t", f"{total_dur:.3f}",
        "-vf", (
            "scale=1920:1080:force_original_aspect_ratio=decrease,"
            "pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=#F6F9FC,fps=30,"
            "subtitles='submission/launch-film/subtitles/subtitles.srt':"
            "force_style='FontName=Segoe UI,FontSize=10,Bold=1,PrimaryColour=&H0040250A,"
            "OutlineColour=&H00FCFAF6,BackColour=&H00000000,BorderStyle=1,Outline=2.4,Shadow=0,MarginV=14,MarginL=120,MarginR=120,Alignment=2'"
        ),
        "-map", "0:v:0",
        "-map", "1:a:0",
        "-map", "2:s:0",
        "-c:v", "libx264", "-profile:v", "high", "-level", "4.1",
        "-pix_fmt", "yuv420p", "-r", "30", "-preset", "medium", "-crf", "18",
        "-c:a", "copy",
        "-c:s", "mov_text", "-metadata:s:s:0", "language=eng",
        "-movflags", "+faststart",
        str(OUT_MP4),
    ])
    shutil.copy2(OUT_MP4, ROOT_MP4)

    probe = json.loads(_run([
        FFPROBE, "-v", "error", "-show_format", "-show_streams", "-of", "json", str(OUT_MP4)
    ]))
    print("\n" + "=" * 72)
    print(f"LAUNCH FILM READY: {OUT_MP4}")
    print(f"ROOT COPY:         {ROOT_MP4}")
    print(f"THUMBNAIL:         {THUMB_PNG}")
    print(f"DURATION:          {float(probe['format']['duration']):.2f}s | SIZE: {OUT_MP4.stat().st_size / (1024*1024):.2f} MB")
    for st in probe.get("streams", []):
        print(f"  Stream #{st['index']}: {st['codec_type']} {st['codec_name']} {st.get('width','')}x{st.get('height','')} fps={st.get('r_frame_rate','')}")
    print("=" * 72)


if __name__ == "__main__":
    main()
