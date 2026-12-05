"""Record real 1920x1080 screen recordings & PNG screenshots of the live ORBIT Forge UI.

Connects to the real running application at http://localhost:3000 (backed by live FastAPI
at http://127.0.0.1:8000 and persisted data/orbit.db). Records smooth, clean, readable
1920x1080 browser video clips into `submission/video/recording/` and high-res PNG
screenshots into `submission/screenshots/`.
"""

from __future__ import annotations

import shutil
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[3]
REC_DIR = ROOT / "submission" / "video" / "recording"
SHOT_DIR = ROOT / "submission" / "screenshots"
APP_URL = "http://localhost:3000"


def _smooth_scroll(page, target_y: int, steps: int = 12, delay: float = 0.08) -> None:
    cur = page.evaluate("window.scrollY")
    for i in range(1, steps + 1):
        y = int(cur + (target_y - cur) * (i / steps))
        page.evaluate(f"window.scrollTo(0, {y})")
        time.sleep(delay)


def _record_scene(browser, clip_name: str, action_fn) -> Path:
    tmp_dir = REC_DIR / f"_tmp_{clip_name}"
    if tmp_dir.exists():
        shutil.rmtree(tmp_dir)
    tmp_dir.mkdir(parents=True, exist_ok=True)

    context = browser.new_context(
        viewport={"width": 1920, "height": 1080},
        record_video_dir=str(tmp_dir),
        record_video_size={"width": 1920, "height": 1080},
        color_scheme="dark",
    )
    page = context.new_page()
    try:
        action_fn(page)
    finally:
        video = page.video
        context.close()
        raw_path = Path(video.path())
        final_path = REC_DIR / f"{clip_name}.webm"
        if final_path.exists():
            final_path.unlink()
        shutil.move(str(raw_path), str(final_path))
        shutil.rmtree(tmp_dir, ignore_errors=True)
        print(f"[RECORDED] {final_path.name} ({final_path.stat().st_size // 1024} KB)")
        return final_path


def _launch_browser(p):
    for channel in ("chrome", "msedge"):
        try:
            return p.chromium.launch(headless=True, channel=channel)
        except Exception as exc:
            print(f"[INFO] Channel {channel} unavailable: {exc}")
    return p.chromium.launch(headless=True)


def main() -> None:
    REC_DIR.mkdir(parents=True, exist_ok=True)
    SHOT_DIR.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        browser = _launch_browser(p)
        try:
            # CLIP 1: Opening Dashboard (Tab A)
            def scene_dashboard(page):
                page.goto(f"{APP_URL}/#dashboard", wait_until="networkidle")
                time.sleep(2.5)
                page.screenshot(path=str(SHOT_DIR / "01_project_dashboard.png"))
                _smooth_scroll(page, 420, steps=16, delay=0.14)
                time.sleep(2.5)
                _smooth_scroll(page, 0, steps=12, delay=0.10)
                time.sleep(2.5)

            _record_scene(browser, "clip_01_dashboard", scene_dashboard)

            # CLIP 2: Coding Task Factory (Tab B Repo Intel + Tab C Task Factory)
            def scene_task_factory(page):
                page.goto(f"{APP_URL}/#repo-intel", wait_until="networkidle")
                time.sleep(2.5)
                page.screenshot(path=str(SHOT_DIR / "02_repo_intelligence.png"))
                _smooth_scroll(page, 500, steps=14, delay=0.12)
                time.sleep(2.0)

                page.goto(f"{APP_URL}/#task-factory", wait_until="networkidle")
                time.sleep(2.5)
                page.screenshot(path=str(SHOT_DIR / "03_coding_task_factory.png"))
                # Click first verified task card/button if present to inspect diff & tests
                btn = page.locator("button:has-text('click-int-range-step-validation'), tr:has-text('click-int-range-step-validation')").first
                if btn.count() > 0:
                    try:
                        btn.click(timeout=2000)
                        time.sleep(2.0)
                    except Exception:
                        pass
                _smooth_scroll(page, 620, steps=18, delay=0.14)
                time.sleep(3.0)
                _smooth_scroll(page, 1150, steps=16, delay=0.14)
                time.sleep(2.5)

            _record_scene(browser, "clip_02_task_factory", scene_task_factory)

            # CLIP 3: Verification Center & Harbor v0.25.0 (Tab D)
            def scene_harbor(page):
                page.goto(f"{APP_URL}/#verification", wait_until="networkidle")
                time.sleep(2.5)
                page.screenshot(path=str(SHOT_DIR / "04_verification_harbor.png"))
                _smooth_scroll(page, 520, steps=16, delay=0.15)
                time.sleep(3.5)
                _smooth_scroll(page, 950, steps=16, delay=0.15)
                time.sleep(3.5)

            _record_scene(browser, "clip_03_harbor", scene_harbor)

            # CLIP 4: Model Intelligence Dashboard (Tab E)
            def scene_models(page):
                page.goto(f"{APP_URL}/#models", wait_until="networkidle")
                time.sleep(3.0)
                page.screenshot(path=str(SHOT_DIR / "05_model_intelligence.png"))
                _smooth_scroll(page, 560, steps=18, delay=0.15)
                time.sleep(3.5)
                _smooth_scroll(page, 1180, steps=18, delay=0.15)
                time.sleep(3.5)
                _smooth_scroll(page, 1750, steps=16, delay=0.14)
                time.sleep(3.0)

            _record_scene(browser, "clip_04_model_intelligence", scene_models)

            # CLIP 5: Outcome Intelligence & Budget Optimizer (Tab F -> Intel, DAG, 3 Scenarios)
            def scene_outcome(page):
                page.goto(f"{APP_URL}/#budget", wait_until="networkidle")
                time.sleep(2.5)
                # Click Intelligence Report sub-tab
                for label, shot, pause, scroll_y in [
                    ("2. Intelligence Report", "06_project_intelligence.png", 3.5, 320),
                    ("3. Requirements & Tasks", "07_requirements_tasks.png", 3.0, 380),
                    ("4. Dependency DAG", "08_dependency_dag.png", 4.0, 260),
                    ("5. Budget & 3 Scenarios", "09_budget_scenarios.png", 4.5, 580),
                ]:
                    tab_btn = page.locator(f"button:has-text('{label}')").first
                    if tab_btn.count() > 0:
                        tab_btn.click()
                        time.sleep(2.0)
                    if label == "4. Dependency DAG":
                        # Click an SVG task node to reveal 8-factor risk evidence inspector
                        node = page.locator("svg g.cursor-pointer").first
                        if node.count() > 0:
                            try:
                                node.click(timeout=2000)
                                time.sleep(1.5)
                            except Exception:
                                pass
                    page.screenshot(path=str(SHOT_DIR / shot))
                    _smooth_scroll(page, scroll_y, steps=14, delay=0.12)
                    time.sleep(pause)
                    _smooth_scroll(page, 0, steps=8, delay=0.08)

            _record_scene(browser, "clip_05_outcome_budget", scene_outcome)

            # CLIP 6: Live Execution Monitor, Approval Center, Outcome Report & Architecture (Tabs G, H, I)
            def scene_execution_and_arch(page):
                # Use domcontentloaded because Tab G opens a live SSE EventSource stream!
                page.goto(f"{APP_URL}/#execution", wait_until="domcontentloaded")
                time.sleep(3.5)
                page.screenshot(path=str(SHOT_DIR / "10_live_workflow_monitor.png"))
                _smooth_scroll(page, 560, steps=16, delay=0.14)
                time.sleep(3.0)
                _smooth_scroll(page, 0, steps=8, delay=0.08)

                # Switch to Approval Center
                ac_btn = page.locator("button:has-text('Approval Center')").first
                if ac_btn.count() > 0:
                    ac_btn.click()
                    time.sleep(2.2)
                    page.screenshot(path=str(SHOT_DIR / "11_approval_center.png"))
                    time.sleep(2.5)

                # Switch to Final Outcome Report (Tab H)
                page.goto(f"{APP_URL}/#report", wait_until="networkidle")
                time.sleep(2.5)
                page.screenshot(path=str(SHOT_DIR / "12_final_outcome_report.png"))
                _smooth_scroll(page, 380, steps=12, delay=0.12)
                time.sleep(2.5)

                # Switch to Interactive System Architecture (Tab I)
                page.goto(f"{APP_URL}/#architecture", wait_until="networkidle")
                time.sleep(2.5)
                page.screenshot(path=str(SHOT_DIR / "13_system_architecture.png"))
                # Click Stage 10 (Budget Optimizer) to inspect live boundaries
                st10 = page.locator("button:has-text('STAGE 10')").first
                if st10.count() > 0:
                    st10.click()
                    time.sleep(1.8)
                _smooth_scroll(page, 460, steps=14, delay=0.12)
                time.sleep(2.5)

            _record_scene(browser, "clip_06_execution_and_arch", scene_execution_and_arch)

        finally:
            browser.close()

    print(f"[DONE] Saved recordings to {REC_DIR} and screenshots to {SHOT_DIR}")


if __name__ == "__main__":
    main()
