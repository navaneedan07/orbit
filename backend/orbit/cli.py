"""ORBIT CLI — End-to-end reproducible command-line driver for the Innodata AI Hackathon."""

from __future__ import annotations

import argparse
import json
import sys

from orbit.api.main import FactoryRequest, RunHarborRequest, run_harbor_package, run_task_factory
from orbit.db import init_db
from orbit.db.session import SessionLocal

DEFAULT_REPO = "https://github.com/pallets/click"
DEFAULT_BASELINE = "08b803cf32ceb2ae6a772c62d5da42757a897d44"


def run_factory_demo(repo_url: str, baseline: str, max_tasks: int, run_harbor: bool) -> int:
    init_db()
    with SessionLocal() as db:
        result = run_task_factory(FactoryRequest(repo_url=repo_url, baseline_commit=baseline, max_tasks=max_tasks), db)
        passed = bool(result["tasks"])
        for task in result["tasks"]:
            package = task["package"]
            if not package or not package["schema_valid"]:
                passed = False
                continue
            if run_harbor:
                trial = run_harbor_package(task["task_id"], RunHarborRequest(), db)
                task["harbor_execution"] = trial
                passed = passed and trial["reproducibility_verified"]
    print(json.dumps(result, indent=2))
    return 0 if passed else 1

def main() -> int:
    parser = argparse.ArgumentParser(prog="orbit", description="ORBIT Coding Task Factory CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_demo = sub.add_parser("run-factory", help="Run end-to-end Coding Task Factory pipeline")
    p_demo.add_argument("--repo", default=DEFAULT_REPO)
    p_demo.add_argument("--baseline", default=DEFAULT_BASELINE)
    p_demo.add_argument("--max-tasks", type=int, default=4)
    p_demo.add_argument("--run-harbor", action="store_true", help="Invoke `harbor run` (requires Docker)")

    args = parser.parse_args()
    if args.cmd == "run-factory":
        return run_factory_demo(args.repo, args.baseline, args.max_tasks, args.run_harbor)
    return 0


if __name__ == "__main__":
    sys.exit(main())
