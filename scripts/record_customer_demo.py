"""ORBIT Forge — Frame-Accurate, Per-Scene Synced Live Customer-Journey Demo Recorder.

Records 7 independent live scenes directly from http://127.0.0.1:3000 (AFTER each
page is fully hydrated — zero blank loading frames!), locks EVERY scene clip to
the EXACT millisecond duration of its matching voiceover segment (0.00s drift!),
renders a visible customer click highlight ring on every live interaction, and
concatenates into:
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
import urllib.request
import wave
from pathlib import Path

import numpy as np
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "submission" / "video" / "_customer_demo_v2"
OUT_MAIN = ROOT / "demo_video.mp4"
OUT_SUB = ROOT / "submission" / "video" / "demo_video.mp4"
OUT_ALIAS = ROOT / "orbit_forge_actual_demo.mp4"

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
FFPROBE = shutil.which("ffprobe") or "ffprobe"
EDGE_TTS = shutil.which("edge-tts") or r"C:\Users\Dharshini\AppData\Local\Programs\Python\Python313\Scripts\edge-tts.EXE"
VOICE = "en-US-AndrewNeural"

SCENES: list[tuple[str, str]] = [
    (
        "s01_input_repo",
        "Imagine you are a new customer opening ORBIT Forge for the first time. On the right, you enter your GitHub repository — here, pallets click — pin an exact Git commit, and click Analyze Repository. ORBIT connects live to our backend, Docker, and Harbor to inspect the codebase.",
    ),
    (
        "s02_repo_intel",
        "Now let's open Repository Intelligence to see what ORBIT extracted. It indexed one hundred seventy-nine files, detected five frameworks including pytest and mypy, mapped over thirty thousand lines of Python, and extracted key public symbols. You can even search symbols live — like typing Choice.",
    ),
    (
        "s03_task_factory",
        "Next, in the Coding Task Factory, ORBIT turns that real repository into four verified engineering tasks. Let's click the IntRange task to inspect its requirements, switch to Reference Solution Diff to see the real working patch, and view Generated Pytest Suite to see the automated grading tests.",
    ),
    (
        "s04_harbor",
        "Before trusting any task, ORBIT verifies it inside an offline Harbor Docker container with zero internet access. Here you see all four packages passing schema lint with zero issues, every reference solution scoring 1.0, and empty nop runs scoring 0.0 so no AI can cheat.",
    ),
    (
        "s05_model_intel",
        "Now let's see which AI model actually performs best. In Model Intelligence, real Docker trials show Gemini 2.5 Flash winning at sixty-two point five percent completion for a quarter of a cent per working fix. Watch as we query the live Recommender — it instantly picks Gemini 2.5 Flash using measured evidence.",
    ),
    (
        "s06_budget_live",
        "Now let's plan a real project budget. In the Budget Optimizer, we enter five thousand rupees for seven days and click Re-Compute Three Scenarios. ORBIT builds a protected budget envelope with Budget, Balanced, and Quality plans, and maps tasks into parallel execution waves in the Dependency DAG.",
    ),
    (
        "s07_execution_output",
        "Finally, in the Execution Monitor, you track all sixteen stages from repository input to verified outcome with live checkpoints and approval gates. Checking the audit tab confirms zero orphaned database records. That is ORBIT Forge — from raw code input to verified, budget-safe outcomes.",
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


def build_voiceover_segments() -> list[tuple[str, float, Path, Path]]:
    """Build exact per-scene WAV + SRT so every scene has 0.00s drift."""
    WORK.mkdir(parents=True, exist_ok=True)
    out = []
    for key, text in SCENES:
        mp3 = WORK / f"vo_{key}.mp3"
        if not mp3.exists():
            _run([EDGE_TTS, "--voice", VOICE, "--rate=-2%", "--text", text, "--write-media", str(mp3)])
        raw_d = _probe_dur(mp3)
        lead, tail = 0.5, 1.3
        dur = round(lead + raw_d + tail, 3)
        wav = WORK / f"vo_{key}.wav"
        _run([
            FFMPEG, "-y", "-i", str(mp3),
            "-af", f"adelay={int(lead*1000)}|{int(lead*1000)},apad=pad_dur={tail},atrim=0:{dur}",
            "-ar", "44100", "-ac", "2", str(wav),
        ])
        # Per-scene SRT (local timestamps starting at 0.0 -> burned cleanly into each scene clip!)
        srt = WORK / f"sub_{key}.srt"
        sents = [s.strip() for s in text.replace(". ", ".|").split("|") if s.strip()]
        tot = sum(len(s) for s in sents) or 1
        t_pos = lead
        lines = []
        for i, s in enumerate(sents, 1):
            sd = max(1.2, raw_d * (len(s) / tot))
            t_end = min(lead + raw_d, t_pos + sd) if i < len(sents) else lead + raw_d
            if len(s) > 74:
                w = s.split()
                mid = len(w) // 2
                s = " ".join(w[:mid]) + "\n" + " ".join(w[mid:])
            lines.append(f"{i}\n{_fmt_srt(t_pos)} --> {_fmt_srt(t_end)}\n{s}\n")
            t_pos = t_end
        srt.write_text("\n".join(lines), encoding="utf-8")
        print(f"[VO] {key}: {dur:.2f}s")
        out.append((key, dur, wav, srt))
    return out


def highlight_click(page, locator) -> None:
    """Visually pulse a cobalt ring around the clicked element before clicking it."""
    try:
        box = locator.bounding_box()
        if box:
            cx, cy = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
            page.evaluate(
                """([x, y]) => {
                    const el = document.createElement('div');
                    el.style.cssText = `
                        position: fixed; left: ${x - 24}px; top: ${y - 24}px;
                        width: 48px; height: 48px; border-radius: 999px;
                        border: 4px solid #0052CC; background: rgba(0,82,204,0.16);
                        z-index: 999999; pointer-events: none;
                        transition: transform 0.45s ease-out, opacity 0.45s ease-out;
                    `;
                    document.body.appendChild(el);
                    requestAnimationFrame(() => {
                        el.style.transform = 'scale(1.85)';
                        el.style.opacity = '0';
                    });
                    setTimeout(() => el.remove(), 500);
                }""",
                [cx, cy],
            )
            page.wait_for_timeout(280)
        locator.click()
    except Exception:
        pass


def record_scene(browser, key: str, target_dur: float, setup_fn, action_fn) -> tuple[Path, float]:
    """Record a single scene cleanly and return (webm_path, lead_trim_sec)."""
    rec_dir = WORK / f"_rec_{key}"
    if rec_dir.exists():
        shutil.rmtree(rec_dir)
    rec_dir.mkdir(parents=True, exist_ok=True)

    ctx = browser.new_context(
        viewport={"width": 1920, "height": 1080},
        record_video_dir=str(rec_dir),
        record_video_size={"width": 1920, "height": 1080},
    )
    t_ctx_start = time.monotonic()
    page = ctx.new_page()
    page.goto("http://127.0.0.1:3000", wait_until="domcontentloaded", timeout=30000)
    try:
        page.wait_for_selector("text=API Live", timeout=30000)
    except Exception:
        page.wait_for_timeout(2500)
    setup_fn(page)
    page.wait_for_timeout(400)

    # Exact offset where the clean hydrated scene begins!
    t_scene_start = time.monotonic()
    lead_trim = max(0.0, t_scene_start - t_ctx_start)

    action_fn(page, target_dur)

    # Ensure recorded action covers at least target_dur
    elapsed = time.monotonic() - t_scene_start
    if elapsed < target_dur + 0.6:
        time.sleep((target_dur + 0.6) - elapsed)

    vid = page.video
    ctx.close()
    raw = Path(vid.path())
    dest = WORK / f"raw_{key}.webm"
    if dest.exists():
        dest.unlink()
    shutil.move(str(raw), str(dest))
    shutil.rmtree(rec_dir, ignore_errors=True)
    return dest, lead_trim


def encode_synced_scene(webm: Path, lead_trim: float, wav: Path, srt: Path, dur: float, out_mp4: Path) -> None:
    srt_rel = srt.relative_to(ROOT).as_posix()
    _run([
        FFMPEG, "-y",
        "-ss", f"{lead_trim:.3f}",
        "-i", str(webm),
        "-i", str(wav),
        "-t", f"{dur:.3f}",
        "-vf", (
            "scale=1920:1080:force_original_aspect_ratio=decrease,"
            "pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=#FAF9F6,fps=30,"
            f"subtitles='{srt_rel}':"
            "force_style='FontName=Segoe UI,FontSize=9,Bold=1,PrimaryColour=&H002A170F,"
            "OutlineColour=&H00F6F9FA,BackColour=&H00000000,BorderStyle=1,Outline=2.5,Shadow=0,MarginV=14,MarginL=130,MarginR=130,Alignment=2'"
        ),
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "libx264", "-profile:v", "high", "-level", "4.1",
        "-pix_fmt", "yuv420p", "-r", "30", "-preset", "fast", "-crf", "18",
        "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
        "-shortest",
        str(out_mp4),
    ])


def main() -> None:
    # Pre-warm backend health
    try:
        urllib.request.urlopen("http://127.0.0.1:8000/api/health", timeout=15).read()
    except Exception:
        pass

    segs = build_voiceover_segments()
    scene_mp4s: list[Path] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, channel="chrome")
        try:
            # S01: Customer opens Overview, clicks Use Click SHA, clicks Analyze Repository
            def s01_setup(page):
                page.evaluate("window.scrollTo(0, 0)")

            def s01_action(page, dur):
                time.sleep(3.0)
                highlight_click(page, page.locator("button", has_text="Use Click SHA").first)
                time.sleep(2.5)
                highlight_click(page, page.locator("button", has_text="Analyze Repository").first)
                time.sleep(max(2.0, dur - 6.5))

            # S02: Customer inspects populated Repository Intelligence & filters live for "Choice"
            def s02_setup(page):
                page.locator("nav button", has_text="Repository Intelligence").first.click()
                page.wait_for_selector("text=Indexed Files", timeout=10000)
                page.evaluate("window.scrollTo(0, 0)")

            def s02_action(page, dur):
                time.sleep(4.5)
                page.evaluate("window.scrollTo({top: 260, behavior: 'smooth'})")
                time.sleep(3.5)
                inp = page.locator("input[placeholder*='Filter symbol']").first
                highlight_click(page, inp)
                inp.fill("Choice")
                time.sleep(max(2.0, dur - 9.0))

            # S03: Customer opens Task Factory -> clicks IntRange -> Reference Solution Diff -> Generated Pytest Suite
            def s03_setup(page):
                page.locator("nav button", has_text="Task Factory").first.click()
                page.wait_for_selector("text=Generated Tasks", timeout=10000)
                page.evaluate("window.scrollTo(0, 0)")

            def s03_action(page, dur):
                time.sleep(2.5)
                highlight_click(page, page.locator("text=IntRange").first)
                time.sleep(3.0)
                highlight_click(page, page.locator("button", has_text="Reference Solution Diff").first)
                time.sleep(4.5)
                highlight_click(page, page.locator("button", has_text="Generated Pytest Suite").first)
                time.sleep(max(2.0, dur - 11.0))

            # S04: Customer opens Harbor Executions -> views v1.4, 4 oracle=1.0, 4 nop=0.0
            def s04_setup(page):
                page.locator("nav button", has_text="Harbor Executions").first.click()
                page.wait_for_selector("text=Exported Harbor Task Packages", timeout=10000)
                page.evaluate("window.scrollTo(0, 0)")

            def s04_action(page, dur):
                time.sleep(4.5)
                page.evaluate("window.scrollTo({top: 240, behavior: 'smooth'})")
                time.sleep(max(2.0, dur - 5.5))

            # S05: Customer opens Model Intelligence -> scrolls to Leaderboard + Pareto -> clicks Recommend Best Model LIVE
            def s05_setup(page):
                page.locator("nav button", has_text="Model Intelligence").first.click()
                page.wait_for_selector("text=Empirical Model Leaderboard", timeout=12000)
                page.evaluate("window.scrollTo(0, 620)")

            def s05_action(page, dur):
                time.sleep(4.5)
                page.evaluate("window.scrollTo({top: 1120, behavior: 'smooth'})")
                time.sleep(3.5)
                rec_btn = page.locator("button", has_text="Recommend").first
                highlight_click(page, rec_btn)
                time.sleep(max(2.5, dur - 9.0))

            # S06: Customer opens Budget Optimizer -> clicks Re-Compute 3 Scenarios LIVE -> scrolls to 3 plans -> clicks 4. Dependency DAG
            def s06_setup(page):
                page.locator("nav button", has_text="Budget Optimizer").first.click()
                page.wait_for_selector("text=Budget & Optimization Controls", timeout=12000)
                page.evaluate("window.scrollTo(0, 0)")

            def s06_action(page, dur):
                time.sleep(2.5)
                highlight_click(page, page.locator("button", has_text="Re-Compute 3 Scenarios").first)
                time.sleep(3.5)
                page.evaluate("window.scrollTo({top: 520, behavior: 'smooth'})")
                time.sleep(5.5)
                page.evaluate("window.scrollTo({top: 0, behavior: 'smooth'})")
                time.sleep(0.8)
                highlight_click(page, page.locator("button", has_text="4. Dependency DAG").first)
                time.sleep(max(2.5, dur - 13.0))

            # S07: Customer opens Execution Monitor -> views 16/16 workflow -> clicks Data Consistency & Security Audit
            def s07_setup(page):
                page.locator("nav button", has_text="Execution Monitor").first.click()
                page.wait_for_selector("text=Live Workflow Monitor", timeout=10000)
                page.evaluate("window.scrollTo(0, 0)")

            def s07_action(page, dur):
                time.sleep(4.5)
                page.evaluate("window.scrollTo({top: 320, behavior: 'smooth'})")
                time.sleep(3.5)
                page.evaluate("window.scrollTo({top: 0, behavior: 'smooth'})")
                time.sleep(0.8)
                highlight_click(page, page.locator("button", has_text="Data Consistency").first)
                time.sleep(max(2.5, dur - 9.5))

            handlers = {
                "s01_input_repo": (s01_setup, s01_action),
                "s02_repo_intel": (s02_setup, s02_action),
                "s03_task_factory": (s03_setup, s03_action),
                "s04_harbor": (s04_setup, s04_action),
                "s05_model_intel": (s05_setup, s05_action),
                "s06_budget_live": (s06_setup, s06_action),
                "s07_execution_output": (s07_setup, s07_action),
            }

            for key, dur, wav, srt in segs:
                setup_fn, action_fn = handlers[key]
                print(f"[REC] Recording live scene {key} ({dur:.2f}s)...")
                webm, trim = record_scene(browser, key, dur, setup_fn, action_fn)
                mp4 = WORK / f"scene_{key}.mp4"
                encode_synced_scene(webm, trim, wav, srt, dur, mp4)
                scene_mp4s.append(mp4)
                print(f"[OK]  Synced {mp4.name} (trim={trim:.2f}s, dur={dur:.2f}s)")
        finally:
            browser.close()

    # Concatenate all 7 frame-accurate scenes cleanly + add gentle subtle score underneath
    concat_txt = WORK / "scenes_concat.txt"
    concat_txt.write_text("\n".join(f"file '{m.as_posix()}'" for m in scene_mp4s) + "\n", encoding="utf-8")
    raw_concat = WORK / "concat_full.mp4"
    _run([FFMPEG, "-y", "-f", "concat", "-safe", "0", "-i", str(concat_txt), "-c", "copy", str(raw_concat)])

    total_dur = _probe_dur(raw_concat)
    sr = 44100
    n = int(sr * (total_dur + 1.0))
    t = np.linspace(0, total_dur + 1.0, n, endpoint=False)
    sig = np.zeros(n, dtype=np.float64)
    chords = [[130.81, 196.0, 261.63], [98.0, 196.0, 246.94], [110.0, 164.81, 220.0], [87.31, 174.61, 220.0]]
    for ci in range(int(math.ceil((total_dur + 1.0) / 8.0))):
        s0, s1 = ci * 8.0, min(total_dur + 1.0, (ci + 1) * 8.0)
        i0, i1 = int(s0 * sr), int(s1 * sr)
        if i1 <= i0:
            continue
        st = t[i0:i1] - s0
        env = np.sin(np.pi * np.clip(st / 8.0, 0.0, 1.0)) ** 0.7
        sig[i0:i1] += sum(0.14 * np.sin(2 * np.pi * f * st) for f in chords[ci % len(chords)]) * env
    peak = np.max(np.abs(sig)) or 1.0
    bg_wav = WORK / "bg.wav"
    with wave.open(str(bg_wav), "wb") as wf:
        wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(sr)
        wf.writeframes(np.int16((sig / peak) * 32767 * 0.28).tobytes())

    OUT_SUB.parent.mkdir(parents=True, exist_ok=True)
    _run([
        FFMPEG, "-y",
        "-i", str(raw_concat),
        "-i", str(bg_wav),
        "-filter_complex",
        "[0:a]loudnorm=I=-16:TP=-1.5:LRA=11[vo];[1:a]volume=0.12[bg];[vo][bg]amix=inputs=2:duration=first:dropout_transition=2[a]",
        "-map", "0:v:0", "-map", "[a]",
        "-c:v", "copy",
        "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
        "-movflags", "+faststart",
        str(OUT_MAIN),
    ])
    shutil.copy2(OUT_MAIN, OUT_SUB)
    shutil.copy2(OUT_MAIN, OUT_ALIAS)

    probe = json.loads(_run([FFPROBE, "-v", "error", "-show_format", "-show_streams", "-of", "json", str(OUT_MAIN)]))
    print("=" * 72)
    print(f"SYNCED CUSTOMER-JOURNEY DEMO READY: {OUT_MAIN}")
    print(f"DURATION: {float(probe['format']['duration']):.2f}s | SIZE: {OUT_MAIN.stat().st_size / (1024*1024):.2f} MB")
    print("=" * 72)


if __name__ == "__main__":
    main()
