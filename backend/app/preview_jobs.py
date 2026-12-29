"""Project-scoped preview control. No Docker access or generated code execution here."""
import re
import secrets
import time
from pathlib import Path

from fastapi import Depends, HTTPException
from sqlalchemy.orm import Session
from .database import get_db
from .models import Project, User
from .security import current_user
from .sandbox_jobs import digest, get_status, read_json, write_json
from .activity_history import begin_operation, reconcile_external

ROOT = Path("/preview-jobs")
TTL = 900
ACTIVE = {"queued", "starting", "ready", "stopping"}


def worker_online():
    try:
        return time.time() - float(read_json(ROOT / "heartbeat.json")["at"]) < 25
    except (OSError, ValueError, KeyError, TypeError):
        return False


def pointer_for(project_id):
    return ROOT / f"project-{project_id}.json"


def state_for(project):
    path = pointer_for(project.id)
    if not path.exists():
        return {"status": "not_started", "worker_online": worker_online()}
    pointer = read_json(path)
    token = pointer["token"]
    state_path = ROOT / f"state-{token}.json"
    state = read_json(state_path) if state_path.exists() else {"status": "queued"}
    status = state.get("status", "error")
    expires = pointer["expires_at"]
    stale = pointer["digest"] != digest(project.generated_code or "")
    stopping = (ROOT / f"stop-{token}").exists()
    if time.time() >= expires and status in ACTIVE:
        status = "expired"
    elif stopping and status in ACTIVE:
        status = "stopping"
    result = {
        "status": status, "stale": stale, "worker_online": worker_online(),
        "expires_at": expires, "message": state.get("message", ""),
    }
    if status == "ready" and not stale and result["worker_online"]:
        result["url"] = f"http://127.0.0.1:3011/p/{token}/"
    return result


def register_preview_routes(app, extract_files, run_lock):
    def owned(db, user, project_id):
        project = db.get(Project, project_id)
        if not project or project.owner_id != user.id:
            raise HTTPException(404, "Project not found")
        return project

    @app.get("/api/projects/{project_id}/preview")
    def preview_status(project_id: int, db: Session = Depends(get_db),
                       user: User = Depends(current_user)):
        result = state_for(owned(db, user, project_id))
        reconcile_external(user.id)
        return result

    @app.post("/api/projects/{project_id}/preview")
    def start_preview(project_id: int, db: Session = Depends(get_db),
                      user: User = Depends(current_user)):
        with run_lock:
            project = owned(db, user, project_id)
            if project.status == "running":
                raise HTTPException(409, "Wait for the workflow to finish")
            if not worker_online():
                raise HTTPException(503, "Preview worker is offline. Start the DevRely workers.")
            source = project.generated_code or ""
            if not source or len(source) > 2_000_000:
                raise HTTPException(400, "No valid saved project source")
            sandbox = get_status(project)
            if sandbox.get("status") != "passed" or sandbox.get("stale"):
                raise HTTPException(409, "Run sandbox tests on the saved code first")
            files = extract_files(source)
            if "backend/main.py" not in files or not any(
                f in files for f in (
                    "frontend/src/main.jsx", "frontend/src/main.tsx",
                    "frontend/src/main.js", "frontend/src/index.jsx",
                    "frontend/src/index.js", "frontend/src/index.tsx"
                )
            ):
                raise HTTPException(400, "Preview supports React entry points with backend/main.py")
            existing = state_for(project)
            if existing["status"] in ACTIVE:
                if existing.get("stale"):
                    raise HTTPException(409, "Stop the old preview first")
                return existing
            # One preview at a time keeps local CPU/memory and the bridge bounded.
            ROOT.mkdir(parents=True, exist_ok=True)
            for old in ROOT.glob("project-*.json"):
                try:
                    other = read_json(old)
                    if other["expires_at"] <= time.time():
                        continue
                    token = other["token"]
                    if not re.fullmatch(r"[a-f0-9]{48}", token):
                        continue
                    path = ROOT / f"state-{token}.json"
                    status = read_json(path).get("status") if path.exists() else "queued"
                    if status in ACTIVE:
                        raise HTTPException(409, "Stop the other active preview first")
                except (ValueError, OSError, KeyError):
                    continue
            token = secrets.token_hex(24)
            expires = time.time() + TTL
            write_json(ROOT / f"launch-{token}.json", {
                "token": token, "expires_at": expires,
                "files": [{"path": name, "content": content} for name, content in files.items()],
            })
            write_json(pointer_for(project_id), {
                "token": token, "digest": digest(source), "expires_at": expires
            })
            begin_operation(project_id, user.id, project.name, "preview",
                            status="queued", worker_ref=token)
            return {"status": "queued", "worker_online": True, "expires_at": expires}

    @app.delete("/api/projects/{project_id}/preview")
    def stop_preview(project_id: int, db: Session = Depends(get_db),
                     user: User = Depends(current_user)):
        with run_lock:
            project = owned(db, user, project_id)
            path = pointer_for(project_id)
            if path.exists():
                token = read_json(path)["token"]
                if re.fullmatch(r"[a-f0-9]{48}", token):
                    (ROOT / f"stop-{token}").touch()
            result = state_for(project)
            reconcile_external(user.id)
            return result
