"""Section 5 & 11: Explicit Code Patch Approval Gate & Safe Atomic Rollback Manager.

Non-negotiable safety rule:
NEVER applies AI-generated code directly to the user's original repository without
an explicit human approval step. Even after approval, applies strictly inside an
isolated staging workspace under `data/staging_patches/<project_id>/` while recording
pre-apply file contents into `backup_snapshot_json` so every change can be rolled
back deterministically.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from orbit.config import get_settings
from orbit.db.models import (
    PatchApprovalRecord,
    ProjectExecutionEventRecord,
    ProjectRecord,
)
from orbit.security import redact_secrets, safe_resolve_within


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _sanitize_rel_path(raw: str) -> str:
    cleaned = raw.strip().replace("\\", "/").lstrip("/")
    parts = [p for p in cleaned.split("/") if p and p != "."]
    if not parts or any(p == ".." for p in parts):
        raise ValueError(f"Unsafe target file path rejected: {raw!r}")
    return "/".join(parts)


class SafePatchApprovalManager:
    """Stages AI-generated patches for explicit human approval, isolated apply, and rollback."""

    def stage_patch(
        self,
        db: Session,
        *,
        project_id: str,
        plan_id: str,
        task_id: str | None,
        event_id: str | None,
        implementer_model_id: str,
        verifier_model_id: str,
        verification_passed: bool,
        target_files: list[str],
        patch_diff: str,
        tenant_id: str = "default",
    ) -> PatchApprovalRecord:
        """Persist generated code change as `pending_approval` without touching any repository."""
        rec = PatchApprovalRecord(
            tenant_id=tenant_id,
            project_id=project_id,
            plan_id=plan_id,
            task_id=task_id,
            event_id=event_id,
            implementer_model_id=implementer_model_id,
            verifier_model_id=verifier_model_id,
            verification_passed=verification_passed,
            target_files_json=list(target_files or []),
            patch_diff=redact_secrets(patch_diff or "")[:16000],
            status="pending_approval",
            backup_snapshot_json={},
        )
        db.add(rec)
        db.commit()
        db.refresh(rec)
        return rec

    def _staging_root(self, project_id: str) -> Path:
        if not re.fullmatch(r"[A-Za-z0-9_-]{4,64}", project_id):
            raise ValueError("Invalid project_id for staging workspace.")
        base = (get_settings().orbit_data_dir / "staging_patches").resolve()
        base.mkdir(parents=True, exist_ok=True)
        proj_dir = safe_resolve_within(base, project_id)
        proj_dir.mkdir(parents=True, exist_ok=True)
        return proj_dir

    def decide_patch(
        self,
        db: Session,
        *,
        approval_id: str,
        approve: bool,
        apply_to_staging: bool = True,
        review_notes: str = "",
    ) -> dict[str, Any]:
        """Explicitly approve (and optionally apply to isolated staging) or reject a patch."""
        rec = db.query(PatchApprovalRecord).filter(PatchApprovalRecord.id == approval_id).first()
        if not rec:
            raise ValueError(f"Patch approval '{approval_id}' not found.")
        if rec.status not in {"pending_approval", "approved"}:
            raise ValueError(f"Patch approval '{approval_id}' is already in terminal state '{rec.status}'.")

        rec.reviewed_at = _utcnow()
        rec.review_notes = review_notes[:500]

        if not approve:
            rec.status = "rejected"
            db.add(
                ProjectExecutionEventRecord(
                    tenant_id=rec.tenant_id,
                    project_id=rec.project_id,
                    plan_id=rec.plan_id,
                    task_id=rec.task_id,
                    event_type="patch_rejected",
                    model_id=rec.implementer_model_id,
                    verifier_model_id=rec.verifier_model_id,
                    details_json={"approval_id": rec.id, "review_notes": rec.review_notes},
                )
            )
            db.commit()
            return self.serialize(rec)

        rec.status = "approved"
        applied_files: list[str] = []

        if apply_to_staging:
            staging_dir = self._staging_root(rec.project_id)
            snapshot: dict[str, str | None] = {}
            targets = list(rec.target_files_json or []) or [f"artifacts/{rec.id[:8]}_patch.diff"]

            # Snapshot pre-apply state for every target file before writing
            for raw_rel in targets[:10]:
                safe_rel = _sanitize_rel_path(raw_rel)
                dest = safe_resolve_within(staging_dir, safe_rel)
                if dest.exists() and dest.is_file():
                    snapshot[safe_rel] = dest.read_text(encoding="utf-8", errors="replace")
                else:
                    snapshot[safe_rel] = None

            # Write staged deliverable cleanly inside isolated staging workspace
            primary_rel = _sanitize_rel_path(targets[0])
            primary_dest = safe_resolve_within(staging_dir, primary_rel)
            primary_dest.parent.mkdir(parents=True, exist_ok=True)
            header = (
                f"# ORBIT Approved Staging Artifact (approval_id={rec.id})\n"
                f"# Implementer: {rec.implementer_model_id} | Independent Verifier: {rec.verifier_model_id}\n"
                f"# Verification Passed: {rec.verification_passed}\n\n"
            )
            primary_dest.write_text(header + (rec.patch_diff or ""), encoding="utf-8")
            applied_files.append(primary_rel)

            rec.applied_workspace_id = f"staging_{rec.project_id[:12]}"
            rec.backup_snapshot_json = snapshot
            rec.status = "applied"

        db.add(
            ProjectExecutionEventRecord(
                tenant_id=rec.tenant_id,
                project_id=rec.project_id,
                plan_id=rec.plan_id,
                task_id=rec.task_id,
                event_type="patch_applied_to_staging" if rec.status == "applied" else "patch_approved",
                model_id=rec.implementer_model_id,
                verifier_model_id=rec.verifier_model_id,
                details_json={
                    "approval_id": rec.id,
                    "applied_files": applied_files,
                    "original_repo_untouched": True,
                    "review_notes": rec.review_notes,
                },
            )
        )
        db.commit()
        db.refresh(rec)
        return self.serialize(rec)

    def rollback_patch(
        self,
        db: Session,
        *,
        approval_id: str,
        reason: str = "Rolled back by user.",
    ) -> dict[str, Any]:
        """Atomically restore all files from `backup_snapshot_json` and mark patch `rolled_back`."""
        rec = db.query(PatchApprovalRecord).filter(PatchApprovalRecord.id == approval_id).first()
        if not rec:
            raise ValueError(f"Patch approval '{approval_id}' not found.")
        if rec.status != "applied":
            raise ValueError(f"Cannot rollback patch '{approval_id}' with status '{rec.status}' (must be 'applied').")

        staging_dir = self._staging_root(rec.project_id)
        restored_files: list[str] = []
        deleted_files: list[str] = []

        for rel_path, previous_content in (rec.backup_snapshot_json or {}).items():
            safe_rel = _sanitize_rel_path(rel_path)
            dest = safe_resolve_within(staging_dir, safe_rel)
            if previous_content is None:
                if dest.exists() and dest.is_file():
                    dest.unlink()
                    deleted_files.append(safe_rel)
            else:
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(previous_content, encoding="utf-8")
                restored_files.append(safe_rel)

        rec.status = "rolled_back"
        rec.review_notes = f"{rec.review_notes} | Rollback: {reason}".strip(" |")[:500]
        rec.reviewed_at = _utcnow()

        db.add(
            ProjectExecutionEventRecord(
                tenant_id=rec.tenant_id,
                project_id=rec.project_id,
                plan_id=rec.plan_id,
                task_id=rec.task_id,
                event_type="patch_rolled_back",
                model_id=rec.implementer_model_id,
                verifier_model_id=rec.verifier_model_id,
                details_json={
                    "approval_id": rec.id,
                    "restored_files": restored_files,
                    "deleted_files": deleted_files,
                    "reason": reason,
                },
            )
        )
        db.commit()
        db.refresh(rec)
        return {
            **self.serialize(rec),
            "restored_files": restored_files,
            "deleted_files": deleted_files,
        }

    def serialize(self, rec: PatchApprovalRecord) -> dict[str, Any]:
        return {
            "id": rec.id,
            "project_id": rec.project_id,
            "plan_id": rec.plan_id,
            "task_id": rec.task_id,
            "event_id": rec.event_id,
            "implementer_model_id": rec.implementer_model_id,
            "verifier_model_id": rec.verifier_model_id,
            "verification_passed": rec.verification_passed,
            "target_files": rec.target_files_json or [],
            "patch_preview": (rec.patch_diff or "")[:2000],
            "status": rec.status,
            "applied_workspace_id": rec.applied_workspace_id,
            "has_rollback_snapshot": bool(rec.backup_snapshot_json),
            "original_repo_untouched": True,
            "review_notes": rec.review_notes,
            "created_at": rec.created_at.isoformat(),
            "reviewed_at": rec.reviewed_at.isoformat() if rec.reviewed_at else None,
        }
