"""ORBIT Forge — Actual Live Product Demo Video Recorder (1920x1080, 30fps).

Records a REAL live screen walkthrough of the running ORBIT Forge web app
(http://localhost:3000 + http://127.0.0.1:8000) driven by Playwright,
synchronized with clear, plain-English narration (en-US-AndrewNeural),
subtle background music, and crisp captions.

Outputs:
  - demo_video.mp4 (workspace root)
  - orbit_forge_actual_demo.mp4 (workspace root)
  - submission/video/demo_video.mp4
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

ROOT = Path(__file__).resolve().parents[1]
WORK_DIR = ROOT / "submission" / "video" / "_actual_demo_build"
OUT_MAIN = ROOT / "demo_video.mp4"
OUT_SUB = ROOT / "submission" / "video" / "demo_video.mp4"
OUT_ALIAS = ROOT / "orbit_forge_actual_demo.mp4"
SRT_PATH = WORK_DIR / "actual_demo.srt"

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
FFPROBE = shutil.which("ffprobe") or "ffprobe"
EDGE_TTS = shutil.which("edge-tts") or r"C:\Users\Dharshini\AppData\Local\Programs\Python\Python313\Scripts\edge-tts.EXE"
VOICE = "en-US-AndrewNeural"

# Each segment: (id, narration_text, min_extra_pad_sec)
SEGMENTS: list[tuple[str, str, float]] = [
    (
        "01_overview",
        "Welcome to the live demo of ORBIT Forge, built for the Innodata AI Hackathon Challenge One. Here is our real running dashboard connected to FastAPI, SQLite, Docker, and Harbor version 0.25. On the overview screen, you can immediately see four verified coding tasks, our lowest measured cost per working solution at a quarter of a cent with Gemini 2.5 Flash, and our completed sixteen-stage workflow.",
        2.0,
    ),
    (
        "02_repo_intel",
        "Let's click into Repository Intelligence. Instead of inventing toy puzzles, ORBIT analyzes a real open-source Python library called pallets click, pinned to an exact Git commit. It maps seven hundred twenty-one code symbols and links existing tests to the exact source files they cover.",
        1.8,
    ),
    (
        "03_task_factory",
        "Next, let's open the Coding Task Factory. Here are four verified engineering tasks generated from the repository. Clicking any task shows its full specification and acceptance criteria. Let's inspect the Reference Solution Diff tab to see the real working patch, and the Generated Pytest Suite tab to see the automated grading tests.",
        2.2,
    ),
    (
        "04_harbor",
        "Now let's check Harbor Executions. Every task is packaged and verified inside an offline Docker container with zero internet access. You can see real oracle runs scoring 1.0 and empty nop runs scoring 0.0, proving that the tests genuinely verify the solution while all two thousand six hundred twenty-eight existing tests pass with zero regressions.",
        2.0,
    ),
    (
        "05_models",
        "Moving to Model Intelligence. ORBIT runs real multi-model benchmarks inside Docker across Gemini and Groq with zero fake or synthetic scores. Scrolling down, you can see our live empirical leaderboard and the Cost versus Completion Pareto chart, proving that Gemini 2.5 Flash delivers the highest completion rate at two and a half times lower cost per working fix.",
        2.2,
    ),
    (
        "06_budget",
        "Next, let's open the Budget Optimizer. First, let's view the interactive Dependency DAG showing which tasks can safely run in parallel waves. Now switching to Budget and Plans: using our real measured benchmark table, ORBIT builds a protected budget envelope and three clear plans — Budget, Balanced, and Quality — strictly enforcing your budget cap.",
        2.2,
    ),
    (
        "07_execution_arch",
        "Finally, let's open the Execution Monitor to see our sixteen-stage crash-resumable workflow with real-time checkpoints, approval gates, and zero orphaned database records. And in System Architecture, every service boundary is documented end to end. Thank you for watching the live demo of ORBIT Forge.",
        2.5,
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


def build_audio_and_srt() -> tuple[dict[str, float], Path, float]:
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    durs: dict[str, float] = {}
    wavs: list[Path] = []
    srt_lines: list[str] = []
    cue = 1
    cursor = 0.0

    for key, text, pad_sec in SEGMENTS:
        mp3 = WORK_DIR / f"vo_{key}.mp3"
        if not mp3.exists():
            _run([EDGE_TTS, "--voice", VOICE, "--rate=-2%", "--text", text, "--write-media", str(mp3)])
        raw_d = _probe_dur(mp3)
        lead = 0.6
        seg_dur = round(lead + raw_d + pad_sec, 3)
        wav = WORK_DIR / f"vo_{key}.wav"
        _run([
            FFMPEG, "-y", "-i", str(mp3),
            "-af", f"adelay={int(lead*1000)}|{int(lead*1000)},apad=pad_dur={pad_sec},atrim=0:{seg_dur}",
            "-ar", "44100", "-ac", "2", str(wav),
        ])
        durs[key] = seg_dur
        wavs.append(wav)

        sents = [s.strip() for s in text.replace(". ", ".|").split("|") if s.strip()]
        tot = sum(len(s) for s in sents) or 1
        t_pos = cursor + lead
        for i, s in enumerate(sents):
            sd = max(1.2, raw_d * (len(s) / tot))
            t_end = min(cursor + lead + raw_d, t_pos + sd) if i < len(sents) - 1 else cursor + lead + raw_d
            if len(s) > 72:
                w = s.split()
                mid = len(w) // 2
                s = " ".join(w[:mid]) + "\n" + " ".join(w[mid:])
            srt_lines.append(f"{cue}\n{_fmt_srt(t_pos)} --> {_fmt_srt(t_end)}\n{s}\n")
            cue += 1
            t_pos = t_end

        cursor += seg_dur
        print(f"[VO] {key}: {seg_dur:.2f}s")

    SRT_PATH.write_text("\n".join(srt_lines), encoding="utf-8")
    lst = WORK_DIR / "concat.txt"
    lst.write_text("\n".join(f"file '{w.as_posix()}'" for w in wavs) + "\n", encoding="utf-8")
    vo_wav = WORK_DIR / "vo_full.wav"
    _run([FFMPEG, "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(vo_wav)])

    # Gentle unobtrusive background bed
    sr = 44100
    n = int(sr * (cursor + 1.5))
    t = np.linspace(0, cursor + 1.5, n, endpoint=False)
    sig = np.zeros(n, dtype=np.float64)
    chords = [[130.81, 196.0, 261.63], [98.0, 196.0, 246.94], [110.0, 164.81, 220.0], [87.31, 174.61, 220.0]]
    for ci in range(int(math.ceil((cursor + 1.5) / 8.0))):
        s0, s1 = ci * 8.0, min(cursor + 1.5, (ci + 1) * 8.0)
        i0, i1 = int(s0 * sr), int(s1 * sr)
        if i1 <= i0:
            continue
        st = t[i0:i1] - s0
        env = np.sin(np.pi * np.clip(st / 8.0, 0.0, 1.0)) ** 0.7
        sig[i0:i1] += sum(0.14 * np.sin(2 * np.pi * f * st) for f in chords[ci % len(chords)]) * env
    peak = np.max(np.abs(sig)) or 1.0
    bg_wav = WORK_DIR / "bg_bed.wav"
    with wave.open(str(bg_wav), "wb") as wf:
        wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(sr)
        wf.writeframes(np.int16((sig / peak) * 32767 * 0.30).tobytes())

    mixed = WORK_DIR / "actual_demo_audio.m4a"
    _run([
        FFMPEG, "-y", "-i", str(vo_wav), "-i", str(bg_wav),
        "-filter_complex",
        "[0:a]loudnorm=I=-16:TP=-1.5:LRA=11[vo];[1:a]volume=0.14[bg];[vo][bg]amix=inputs=2:duration=first:dropout_transition=2[a]",
        "-map", "[a]", "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2", str(mixed),
    ])
    return durs, mixed, cursor


def wait_until(start_ts: float, target_sec: float) -> None:
    rem = (start_ts + target_sec) - time.monotonic()
    if rem > 0.05:
        time.sleep(rem)


def record_live_app(durs: dict[str, float]) -> Path:
    rec_dir = WORK_DIR / "_rec"
    if rec_dir.exists():
        shutil.rmtree(rec_dir)
    rec_dir.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, channel="chrome")
        ctx = browser.new_context(
            viewport={"width": 1920, "height": 1080},
            record_video_dir=str(rec_dir),
            record_video_size={"width": 1920, "height": 1080},
        )
        page = ctx.new_page()

        # Pre-warm backend health endpoint so Docker probe is cached
        import urllib.request
        try:
            urllib.request.urlopen("http://127.0.0.1:8000/api/health", timeout=15).read()
        except Exception:
            pass

        # Pre-load live app before starting synchronized narration clock
        page.goto("http://127.0.0.1:3000", wait_until="domcontentloaded", timeout=30000)
        try:
            page.wait_for_selector("text=API Live", timeout=45000)
        except Exception:
            page.wait_for_timeout(3000)
        page.wait_for_timeout(800)

        t0 = time.monotonic()
        mark = 0.0

        # 01: Overview
        mark += durs["01_overview"]
        time.sleep(max(1.0, durs["01_overview"] * 0.45))
        page.evaluate("window.scrollTo({top: 260, behavior: 'smooth'})")
        wait_until(t0, mark - 1.2)
        page.evaluate("window.scrollTo({top: 0, behavior: 'smooth'})")
        wait_until(t0, mark)

        # 02: Repository Intelligence
        page.locator("nav button", has_text="Repository Intelligence").first.click()
        mark += durs["02_repo_intel"]
        time.sleep(max(1.0, durs["02_repo_intel"] * 0.45))
        page.evaluate("window.scrollTo({top: 320, behavior: 'smooth'})")
        wait_until(t0, mark)

        # 03: Coding Task Factory (Specs -> Diff -> Pytest Suite)
        page.locator("nav button", has_text="Task Factory").first.click()
        page.evaluate("window.scrollTo({top: 0, behavior: 'instant'})")
        seg_start = mark
        mark += durs["03_task_factory"]
        time.sleep(max(1.0, durs["03_task_factory"] * 0.32))
        try:
            page.locator("button", has_text="Reference Solution Diff").first.click()
        except Exception:
            pass
        time.sleep(max(1.0, durs["03_task_factory"] * 0.30))
        try:
            page.locator("button", has_text="Generated Pytest Suite").first.click()
        except Exception:
            pass
        wait_until(t0, mark)

        # 04: Harbor Executions
        page.locator("nav button", has_text="Harbor Executions").first.click()
        page.evaluate("window.scrollTo({top: 0, behavior: 'instant'})")
        mark += durs["04_harbor"]
        time.sleep(max(1.0, durs["04_harbor"] * 0.45))
        page.evaluate("window.scrollTo({top: 320, behavior: 'smooth'})")
        wait_until(t0, mark)

        # 05: Model Intelligence (Leaderboard + Pareto Scatter Plot)
        page.locator("nav button", has_text="Model Intelligence").first.click()
        page.evaluate("window.scrollTo({top: 0, behavior: 'instant'})")
        mark += durs["05_models"]
        time.sleep(max(1.0, durs["05_models"] * 0.30))
        page.evaluate("window.scrollTo({top: 620, behavior: 'smooth'})")
        time.sleep(max(1.0, durs["05_models"] * 0.35))
        page.evaluate("window.scrollTo({top: 1180, behavior: 'smooth'})")
        wait_until(t0, mark)

        # 06: Budget Optimizer (Dependency DAG -> Budget & 3 Plans)
        page.locator("nav button", has_text="Budget Optimizer").first.click()
        page.evaluate("window.scrollTo({top: 0, behavior: 'instant'})")
        mark += durs["06_budget"]
        time.sleep(1.2)
        try:
            page.locator("button", has_text="4. Dependency DAG").first.click()
        except Exception:
            pass
        time.sleep(max(1.5, durs["06_budget"] * 0.32))
        try:
            page.locator("button", has_text="5. Budget & Plans").first.click()
        except Exception:
            pass
        time.sleep(max(1.5, durs["06_budget"] * 0.25))
        page.evaluate("window.scrollTo({top: 520, behavior: 'smooth'})")
        wait_until(t0, mark)

        # 07: Execution Monitor & System Architecture
        page.locator("nav button", has_text="Execution Monitor").first.click()
        page.evaluate("window.scrollTo({top: 0, behavior: 'instant'})")
        mark += durs["07_execution_arch"]
        time.sleep(max(1.5, durs["07_execution_arch"] * 0.50))
        page.locator("nav button", has_text="System Architecture").first.click()
        page.evaluate("window.scrollTo({top: 0, behavior: 'instant'})")
        wait_until(t0, mark + 0.5)

        vid = page.video
        ctx.close()
        browser.close()
        raw = Path(vid.path())
        master = WORK_DIR / "live_screen_master.webm"
        if master.exists():
            master.unlink()
        shutil.move(str(raw), str(master))
        shutil.rmtree(rec_dir, ignore_errors=True)
        return master


def main() -> None:
    durs, audio_m4a, total_dur = build_audio_and_srt()
    screen_webm = record_live_app(durs)

    OUT_SUB.parent.mkdir(parents=True, exist_ok=True)
    srt_rel = SRT_PATH.relative_to(ROOT).as_posix()
    _run([
        FFMPEG, "-y",
        "-i", str(screen_webm),
        "-i", str(audio_m4a),
        "-i", str(SRT_PATH),
        "-t", f"{total_dur:.3f}",
        "-vf", (
            "scale=1920:1080:force_original_aspect_ratio=decrease,"
            "pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=#FAF9F6,fps=30,"
            f"subtitles='{srt_rel}':"
            "force_style='FontName=Segoe UI,FontSize=10,Bold=1,PrimaryColour=&H00FFFFFF,"
            "OutlineColour=&H002A170F,BackColour=&HC02A170F,BorderStyle=3,Outline=5,Shadow=0,MarginV=14,MarginL=120,MarginR=120,Alignment=2'"
        ),
        "-map", "0:v:0", "-map", "1:a:0", "-map", "2:s:0",
        "-c:v", "libx264", "-profile:v", "high", "-level", "4.1",
        "-pix_fmt", "yuv420p", "-r", "30", "-preset", "medium", "-crf", "18",
        "-c:a", "copy", "-c:s", "mov_text", "-metadata:s:s:0", "language=eng",
        "-movflags", "+faststart",
        str(OUT_MAIN),
    ])
    shutil.copy2(OUT_MAIN, OUT_SUB)
    shutil.copy2(OUT_MAIN, OUT_ALIAS)

    probe = json.loads(_run([FFPROBE, "-v", "error", "-show_format", "-show_streams", "-of", "json", str(OUT_MAIN)]))
    print("=" * 72)
    print(f"ACTUAL LIVE DEMO VIDEO READY: {OUT_MAIN}")
    print(f"COPIES: {OUT_SUB} & {OUT_ALIAS}")
    print(f"DURATION: {float(probe['format']['duration']):.2f}s | SIZE: {OUT_MAIN.stat().st_size / (1024*1024):.2f} MB")
    print("=" * 72)


if __name__ == "__main__":
    main()
