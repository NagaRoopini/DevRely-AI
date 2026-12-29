import json
import hashlib
import uuid
import re
import time
from pathlib import Path

from fastapi import Depends, HTTPException
from sqlalchemy.orm import Session

from .database import get_db
from .models import Project, User
from .security import current_user
from .activity_history import begin_operation, reconcile_external

ROOT = Path("/sandbox-jobs")


def digest(source):
    return hashlib.sha256(source.encode("utf-8")).hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    temp.write_text(json.dumps(data), encoding="utf-8")
    temp.replace(path)


def worker_online():
    try:
        return time.time() - float(read_json(ROOT / "heartbeat.json")["at"]) < 30
    except (OSError, ValueError, KeyError, TypeError):
        return False


def get_status(project):
    pointer = ROOT / f"latest-{project.id}.json"

    if not pointer.exists():
        return {"status": "not_started", "worker_online": worker_online()}

    job = read_json(pointer)
    job_id = job["job_id"]
    stale = job["digest"] != digest(project.generated_code or "")

    result = ROOT / f"result-{job_id}.json"

    if result.exists():
        return {**read_json(result), "stale": stale, "worker_online": worker_online()}

    request = ROOT / f"job-{job_id}.json"
    if not request.exists() or time.time() - request.stat().st_mtime > 300:
        return {"status": "error", "stale": stale, "worker_online": worker_online(),
                "error": "Sandbox job expired. Start the worker and run a new test."}
    started = ROOT / f"started-{job_id}"

    return {
        "status": "running" if started.exists() else "queued",
        "stale": stale,
        "worker_online": worker_online(),
    }


def register_sandbox_routes(app, extract_files, run_lock):

    @app.post("/api/projects/{project_id}/sandbox-test")
    def start_test(
        project_id: int,
        db: Session = Depends(get_db),
        user: User = Depends(current_user),
    ):
        with run_lock:
            project = db.get(Project, project_id)

            if not project or project.owner_id != user.id:
                raise HTTPException(404, "Project not found")

            if project.status == "running":
                raise HTTPException(409, "Workflow is running")

            if not worker_online():
                raise HTTPException(503, "Sandbox worker is offline. Start the DevRely workers.")
            if get_status(project)["status"] in ("queued", "running"):
                raise HTTPException(409, "Sandbox test already queued")

            source = project.generated_code or ""

            if not source or len(source) > 2000000:
                raise HTTPException(400, "Invalid project source size")

            files = extract_files(source)

            job_id = uuid.uuid4().hex

            job = {
                "job_id": job_id,
                "files": [
                    {"path": name, "content": content}
                    for name, content in files.items()
                ]
            }

            write_json(ROOT / f"job-{job_id}.json", job)

            write_json(
                ROOT / f"latest-{project_id}.json",
                {
                    "job_id": job_id,
                    "digest": digest(source)
                }
            )

            begin_operation(project_id, user.id, project.name, "sandbox",
                            status="queued", worker_ref=job_id)
            return {"status": "queued"}

    @app.get("/api/projects/{project_id}/sandbox-test")
    def test_status(
        project_id: int,
        db: Session = Depends(get_db),
        user: User = Depends(current_user),
    ):
        project = db.get(Project, project_id)

        if not project or project.owner_id != user.id:
            raise HTTPException(404, "Project not found")

        result = get_status(project)
        reconcile_external(user.id)
        return result
