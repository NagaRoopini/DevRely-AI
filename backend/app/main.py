
from fastapi import FastAPI, Depends, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from sqlalchemy import select, update, func
import os
from pathlib import Path
from contextlib import asynccontextmanager

from .config import settings
from .database import Base, engine, get_db
from .models import User, Project
from .schemas import RegisterIn, LoginIn, UserOut, ProjectIn, ProjectOut
from .security import hash_password, verify_password, make_token, current_user
from .agents import run_workflow, AgentError, is_react_fastapi, REACT_FASTAPI_FILES, validate_source
from .workflow_progress import WorkflowProgress
from .cloud_limits import consume, db_gate, ai_ready
from .cloud_jobs import register_cloud_routes, recover_cloud_jobs, busy_cloud
from .agent_monitor import agent_session, recover_agent_calls
from .account_data import account_options
from .activity_history import (OperationRecord, ActivityEvent, begin_operation, finish_operation, record_action,
                               update_generation, recover_interrupted, register_activity_routes)

import threading
import logging


logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("codepilot.api")

from .password_recovery import register_password_recovery_routes

Base.metadata.create_all(bind=engine)

runs: dict[int, dict] = {}
run_lock = threading.Lock()


# Recover interrupted workflows after backend restart

@asynccontextmanager
async def lifespan(app: FastAPI):
    with Session(bind=engine) as db:
        result = db.execute(
            update(Project)
            .where(Project.status == "running")
            .values(status="failed")
        )
        db.commit()

        logger.info(
            "Recovered interrupted workflows: %s",
            result.rowcount,
        )

    recover_interrupted()
    recover_agent_calls()
    recover_cloud_jobs()
    yield


app = FastAPI(
    title="DevRely AI API",
    version="1.0.0",
    lifespan=lifespan,
)

if settings.cors_origins.strip():
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            x.strip()
            for x in settings.cors_origins.split(",")
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )


# Health check

@app.get("/health")
def health():
    return {
        "status": "ok",
        "service": "DevRely AI",
    }


# Authentication

@app.post("/api/auth/register")
def register(
    data: RegisterIn,
    db: Session = Depends(get_db),
):
    db_gate(db)
    if (db.scalar(select(func.count()).select_from(User)) or 0) >= 60:
        raise HTTPException(429, "This free deployment has reached its account limit.")
    if len(data.name.strip()) < 1 or len(data.name.strip()) > 120:
        raise HTTPException(400, "Name must contain 1â€“120 characters")
    if len(data.password.encode("utf-8")) > 72:
        raise HTTPException(400, "Password must be at most 72 UTF-8 bytes")
    if len(data.password) < 8:
        raise HTTPException(
            400,
            "Password must contain at least 8 characters",
        )

    if db.scalar(
        select(User).where(User.email == data.email)
    ):
        raise HTTPException(
            409,
            "Email is already registered",
        )

    user = User(
        name=data.name.strip(),
        email=data.email,
        password_hash=hash_password(data.password),
    )

    db.add(user)
    db.commit()
    db.refresh(user)

    return {
        "access_token": make_token(user.id),
        "token_type": "bearer",
        "user": UserOut.model_validate(user),
    }


@app.post("/api/auth/login")
def login(
    data: LoginIn,
    db: Session = Depends(get_db),
):
    if len(data.password.encode("utf-8")) > 72:
        raise HTTPException(401, "Incorrect email or password")
    user = db.scalar(
        select(User).where(User.email == data.email).with_for_update()
    )

    if not user or not verify_password(
        data.password,
        user.password_hash,
    ):
        raise HTTPException(
            401,
            "Incorrect email or password",
        )

    account = account_options(db, user.id)
    if account and account.disabled:
        raise HTTPException(403, "Account access is disabled")

    return {
        "access_token": make_token(user.id, account.credential_version if account else 0),
        "token_type": "bearer",
        "user": UserOut.model_validate(user),
    }


@app.get("/api/auth/me", response_model=UserOut)
def me(user: User = Depends(current_user)):
    return user


# Project management

@app.get(
    "/api/projects",
    response_model=list[ProjectOut],
)
def list_projects(
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    return list(
        db.scalars(
            select(Project)
            .where(Project.owner_id == user.id)
            .order_by(Project.updated_at.desc())
        )
    )


@app.post(
    "/api/projects",
    response_model=ProjectOut,
)
def create_project(
    data: ProjectIn,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    check_demo_project_limit(db, user.id)
    if not data.name.strip() or not data.prompt.strip():
        raise HTTPException(400, "Name and description are required")
    project = Project(
        owner_id=user.id,
        name=data.name.strip(),
        prompt=data.prompt.strip(),
    )

    db.add(project)
    db.commit()
    db.refresh(project)
    record_action(project.id, user.id, project.name, "Project created")

    return project


def check_demo_project_limit(db, owner_id):
    # Lock the owner row while checking the per-user project limit.
    db.scalar(select(User).where(User.id == owner_id).with_for_update())
    count = db.scalar(select(func.count()).select_from(Project).where(Project.owner_id == owner_id)) or 0
    if count >= 5:
        raise HTTPException(429, "This free deployment allows five saved projects per account.")


@app.post("/api/projects/demo", response_model=ProjectOut)
def import_demo(db: Session = Depends(get_db), user: User = Depends(current_user)):
    check_demo_project_limit(db, user.id)
    root = Path(__file__).resolve().parents[1] / "demo_sample"
    files = REACT_FASTAPI_FILES
    code = "\n\n".join(f"FILE: {name}\n```\n{(root / name).read_text(encoding='utf-8').rstrip()}\n```" for name in files)
    project = Project(owner_id=user.id, name="Todo application â€” example",
        prompt="Explore a prebuilt React and FastAPI Todo sample. This is imported source, not new AI generation.",
        status="review", generated_plan="Example architecture: React frontend, FastAPI CRUD API, SQLite database.",
        generated_code=code, test_report="Prebuilt example imported. Run sandbox tests to validate this source.")
    db.add(project); db.commit(); db.refresh(project)
    record_action(project.id, user.id, project.name, "Example project imported")
    return project


# AI workflow execution

@agent_session
def execute_run(
    project_id: int,
    owner_id: int,
    prompt: str,
    progress: WorkflowProgress,
    history_id=None,
    resume=None,
):
    def publish(snapshot):
        with run_lock:
            current = runs.get(project_id)
            if current is not None and current.get("status") == "running":
                current["progress"] = snapshot
                current["stage"] = snapshot.get("stage")
        update_generation(history_id, snapshot)

    progress.on_change = publish
    try:
        logger.info(
            "PROJECT WORKFLOW START: %s",
            project_id,
        )

        def save_checkpoint(plan, code):
            with Session(bind=engine) as db:
                project = db.get(Project, project_id)
                if not project or project.owner_id != owner_id:
                    raise AgentError("Project no longer exists.")

                project.generated_plan = plan
                project.generated_code = code
                project.test_report = ""
                db.commit()

            logger.info("CHECKPOINT SAVED: Project %s", project_id)

        result = run_workflow(prompt, checkpoint=save_checkpoint, progress=progress, resume=resume)

        with Session(bind=engine) as db:
            project = db.get(Project, project_id)

            if not project or project.owner_id != owner_id:
                raise AgentError("Project no longer exists.")

            project.generated_plan = result["plan"]
            project.generated_code = result["code"]

            project.test_report = (
                result["test"]
                + "\n\nFIXER NOTES\n"
                + result["fix"]
            )

            project.status = "review"

            db.commit()

        progress.complete()
        with run_lock:
            runs[project_id] = {
                "status": "completed",
                **result,
                "progress": progress.snapshot(),
            }

        logger.info(
            "PROJECT WORKFLOW COMPLETED: %s",
            project_id,
        )

    except Exception as exc:
        logger.exception(
            "WORKFLOW FAILED for project %s",
            project_id,
        )

        try:
            with Session(bind=engine) as db:
                project = db.get(Project, project_id)

                if project and project.owner_id == owner_id:
                    project.status = "failed"
                    db.commit()

        except Exception:
            logger.exception(
                "Failed to update project status"
            )

        progress.fail(str(exc))
        with run_lock:
            runs[project_id] = {
                "status": "failed",
                "error": str(exc),
                "progress": progress.snapshot(),
            }


# Start workflow

def resumable_checkpoint(db, project):
    """Only resume an incomplete, unedited React/FastAPI generation checkpoint.
    A completed project or modified source always starts a new workflow.
    """
    if (project.status != "failed" or not is_react_fastapi(project.prompt)
        or not project.generated_plan or not project.generated_code or project.test_report):
        return None
    try:
        record = db.scalar(select(OperationRecord).where(
            OperationRecord.project_id == project.id,
            OperationRecord.owner_id == project.owner_id,
            OperationRecord.kind == "generation",
        ).order_by(OperationRecord.started_at.desc()))
        if record is None or record.status not in {"interrupted", "failed"}:
            return None
        import json
        snapshot = json.loads(record.progress_json or "{}")
        if snapshot.get("stage") != "coder" or snapshot.get("total_files") != len(REACT_FASTAPI_FILES):
            return None
        if db.scalar(select(ActivityEvent.id).where(
            ActivityEvent.project_id == project.id,
            ActivityEvent.owner_id == project.owner_id,
            ActivityEvent.kind == "project",
            ActivityEvent.created_at >= record.started_at,
        ).limit(1)) is not None:
            return None
        saved = extract_generated_files(project.generated_code)
        count = len(saved)
        if not 0 < count < len(REACT_FASTAPI_FILES) or list(saved) != REACT_FASTAPI_FILES[:count]:
            return None
        if snapshot.get("files_completed") != count:
            return None
        for filename, source in saved.items():
            validate_source(filename, source)
        return {"plan": project.generated_plan, "files": saved}
    except Exception:
        logger.exception("Could not resume checkpoint; a fresh workflow will be started")
        return None

@app.post("/api/projects/{project_id}/run")
def start_run(
    project_id: int,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    project = db.get(Project, project_id)

    if not project or project.owner_id != user.id:
        raise HTTPException(404, "Project not found")

    with run_lock:
        if runs.get(project_id, {}).get("status") == "running":
            raise HTTPException(
                409,
                "Workflow already running",
            )

        db_gate(db)
        if not ai_ready():
            raise HTTPException(503,"Groq API key is not configured in Render.")
        if busy_cloud(db):
            raise HTTPException(409,"Wait for the cloud sandbox or stop the preview first.")
        if db.scalar(select(Project.id).where(Project.status=="running").limit(1)) is not None:
            raise HTTPException(409,"Another AI workflow is running. Try again shortly.")
        consume(db,user.id,"ai_operation")
        resume = resumable_checkpoint(db, project)
        try:
            project.status = "running"
            db.commit()

        except Exception:
            db.rollback()
            raise

        progress = WorkflowProgress()
        history_id = begin_operation(project_id, user.id, project.name, "generation")
        runs[project_id] = {
            "status": "running",
            "stage": "AI Manager",
            "progress": progress.snapshot(),
        }

    background.add_task(
        execute_run,
        project.id,
        user.id,
        project.prompt,
        progress,
        history_id,
        resume,
    )

    return {
        "status": "running",
        "project_id": project.id,
        "progress": progress.snapshot(),
    }


# Workflow status

@app.get("/api/projects/{project_id}/run")
def run_status(
    project_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    project = db.get(Project, project_id)

    if not project or project.owner_id != user.id:
        raise HTTPException(404, "Project not found")

    with run_lock:
        current_run = runs.get(project_id)

        if current_run is not None:
            return current_run.copy()

        status = project.status

        if status == "running":
            status = "failed"
            project.status = "failed"
            db.commit()

        if status == "review":
            status = "completed"

        response = {
            "status": status,
            "plan": project.generated_plan,
            "code": project.generated_code,
            "test": project.test_report,
        }

        if status == "failed":
            response["error"] = (
                "Previous workflow failed or was interrupted. "
                "You can run the workflow again."
            )

        return response


# Get project

@app.get(
    "/api/projects/{project_id}",
    response_model=ProjectOut,
)
def get_project(
    project_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    project = db.get(Project, project_id)

    if not project or project.owner_id != user.id:
        raise HTTPException(404, "Project not found")

    return project


# Update project

@app.patch("/api/projects/{project_id}")
def update_project(
    project_id: int,
    data: dict,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    project = db.get(Project, project_id)

    if not project or project.owner_id != user.id:
        raise HTTPException(404, "Project not found")

    with run_lock:
        if runs.get(project_id, {}).get("status") == "running":
            raise HTTPException(
                409,
                "Cannot edit while workflow is running",
            )

        if busy_cloud(db,project):
            raise HTTPException(409,"Wait for the cloud sandbox or stop the preview first.")
        for field in ("name", "prompt"):
            if field in data:
                value = str(data[field]).strip()
                if not value or len(value) > (160 if field == "name" else 3000):
                    raise HTTPException(400, "Invalid project name or description length")
                setattr(project, field, value)

        db.commit()
        db.refresh(project)
        record_action(project.id, user.id, project.name, "Project updated")

    return project


# Delete project

@app.delete("/api/projects/{project_id}")
def delete_project(
    project_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    project = db.get(Project, project_id)

    if not project or project.owner_id != user.id:
        raise HTTPException(404, "Project not found")

    with run_lock:
        if runs.get(project_id, {}).get("status") == "running":
            raise HTTPException(
                409,
                "Cannot delete while workflow is running",
            )

        if busy_cloud(db,project):
            raise HTTPException(409,"Wait for the cloud sandbox or stop the preview first.")
        project_name = project.name
        db.delete(project)
        db.commit()

        runs.pop(project_id, None)
        record_action(project_id, user.id, project_name, "Project deleted")

    return {"deleted": True}



# Generated code editing and ZIP download

import io
import re
import zipfile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field


class CodeUpdateIn(BaseModel):
    generated_code: str = Field(
        min_length=1,
        max_length=400000,
    )


def extract_generated_files(source: str):
    sections = re.split(r"^FILE:[ \t]*", source, flags=re.MULTILINE)
    files = {}

    if sections[0].strip():
        raise HTTPException(400, "Invalid generated code format")

    for section in sections[1:]:
        path, separator, content = section.partition("\n")

        if not separator:
            raise HTTPException(400, "Invalid file section")

        path = path.strip()

        if (
            not path
            or len(path) > 240
            or "\\" in path
            or ":" in path
            or any(ord(c) < 32 for c in path)
            or any(
                part in ("", ".", "..")
                for part in path.split("/")
            )
        ):
            raise HTTPException(400, "Invalid file path")

        if path.casefold() in {p.casefold() for p in files}:
            raise HTTPException(400, "Duplicate file path")

        content = content.strip("\r\n")

        if not re.match(r"^```[^\n]*\n", content):
            raise HTTPException(400, "Missing opening code fence")

        if not re.search(r"\n```[ \t]*$", content):
            raise HTTPException(400, "Missing closing code fence")

        content = re.sub(
            r"^```[^\n]*\n",
            "",
            content,
            count=1,
        )

        content = re.sub(
            r"\n```[ \t]*$",
            "",
            content,
            count=1,
        )

        files[path] = content

    if not files or len(files) > 100:
        raise HTTPException(400, "Invalid generated file count")

    return files


@app.put(
    "/api/projects/{project_id}/code",
    response_model=ProjectOut,
)
def save_project_code(
    project_id: int,
    data: CodeUpdateIn,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    with run_lock:
        project = db.get(Project, project_id)

        if not project or project.owner_id != user.id:
            raise HTTPException(404, "Project not found")

        if (
            project.status == "running"
            or runs.get(project_id, {}).get("status") == "running"
        ):
            raise HTTPException(
                409,
                "Cannot save while workflow is running",
            )

        if busy_cloud(db,project):
            raise HTTPException(409,"Wait for the cloud sandbox or stop the preview first.")
        extract_generated_files(data.generated_code)

        project.generated_code = data.generated_code
        project.test_report = (
            "Code was manually edited. "
            "Previous review is no longer valid. "
            "Testing is required."
        )

        db.commit()
        db.refresh(project)

        runs.pop(project_id, None)

        record_action(project.id, user.id, project.name, "Source code saved")
        logger.info(
            "PROJECT CODE SAVED: %s",
            project_id,
        )

        return project


@app.get("/api/projects/{project_id}/download")
def download_project(
    project_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    with run_lock:
        project = db.get(Project, project_id)

        if not project or project.owner_id != user.id:
            raise HTTPException(404, "Project not found")

        if (
            project.status == "running"
            or runs.get(project_id, {}).get("status") == "running"
        ):
            raise HTTPException(409, "Workflow is running")

        if not project.generated_code:
            raise HTTPException(400, "No generated code available")

        files = extract_generated_files(project.generated_code)

        filename = re.sub(
            r"[^a-zA-Z0-9_-]+",
            "-",
            project.name,
        ).strip("-")[:80] or "devrely-project"

    buffer = io.BytesIO()

    with zipfile.ZipFile(
        buffer,
        "w",
        compression=zipfile.ZIP_DEFLATED,
    ) as archive:
        for path, content in files.items():
            archive.writestr(path, content)

    buffer.seek(0)
    record_action(project_id, user.id, project.name, "Project ZIP exported")

    return StreamingResponse(
        buffer,
        media_type="application/zip",
        headers={
            "Content-Disposition":
                f'attachment; filename="{filename}.zip"'
        },
    )


# Test and repair existing project code
from .auto_repair import validate_and_repair
from .agents import ask_agent, clean_code, validate_source
import json


@agent_session
def execute_repair(project_id, owner_id, prompt, source, history_id=None):
    try:
        files = extract_generated_files(source)

        def repair(filename, content, errors):
            candidate = clean_code(
                ask_agent(
                    f"Coder Repair - {filename}",
                    (
                        "Return only the complete corrected source file. "
                        "Fix the reported errors. Preserve all endpoints "
                        "and existing functionality. No explanations."
                    ),
                    (
                        f"Project: {prompt}\n"
                        f"File: {filename}\n"
                        f"Errors: {json.dumps(errors)}\n"
                        f"Source:\n{content}"
                    ),
                    3000,
                )
            )

            validate_source(filename, candidate)

            if re.search(r"^FILE:[ \t]*", candidate, re.MULTILINE):
                raise AgentError("Invalid repair output.")

            return candidate

        repaired, report = validate_and_repair(
            files, repair, max_attempts=2
        )

        code = "\n\n".join(
            f"FILE: {name}\n```\n{content}\n```"
            for name, content in repaired.items()
        )

        extract_generated_files(code)

        test_report = (
            "AUTOMATED STATIC VALIDATION\n"
            + json.dumps(report, indent=2)
        )

        with Session(bind=engine) as db:
            project = db.get(Project, project_id)

            if not project or project.owner_id != owner_id:
                raise AgentError("Project not found.")

            project.generated_code = code
            project.test_report = test_report
            project.status = "review"
            plan = project.generated_plan
            db.commit()

        with run_lock:
            runs[project_id] = {
                "status": "completed",
                "plan": plan,
                "code": code,
                "test": test_report,
                "fix": "Static repair cycle completed. Review results."
            }
        issue_count = sum(bool(item.get("issues")) for item in report.get("results", []))
        finish_operation(history_id, "completed",
                         f"Static review finished; {issue_count} file(s) with remaining issues",
                         {"files_with_issues": issue_count})

    except Exception as exc:
        logger.exception("TEST AND FIX FAILED")
        finish_operation(history_id, "failed", "Static test and fix did not complete")

        with Session(bind=engine) as db:
            project = db.get(Project, project_id)
            if project and project.owner_id == owner_id:
                project.status = "failed"
                db.commit()

        with run_lock:
            runs[project_id] = {
                "status": "failed",
                "error": str(exc)
            }


@app.post("/api/projects/{project_id}/test-fix")
def test_and_fix(
    project_id: int,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    with run_lock:
        project = db.get(Project, project_id)

        if not project or project.owner_id != user.id:
            raise HTTPException(404, "Project not found")

        if (
            project.status == "running"
            or runs.get(project_id, {}).get("status") == "running"
        ):
            raise HTTPException(409, "Workflow already running")

        if not project.generated_code:
            raise HTTPException(400, "Generate code first")

        db_gate(db)
        if not ai_ready():
            raise HTTPException(503,"Groq API key is not configured in Render.")
        if busy_cloud(db) or db.scalar(select(Project.id).where(Project.status=="running").limit(1)) is not None:
            raise HTTPException(409,"Wait for active workflow or sandbox.")
        extract_generated_files(project.generated_code)
        consume(db,user.id,"ai_operation")

        prompt = project.prompt
        source = project.generated_code
        owner_id = user.id

        project.status = "running"
        db.commit()

        history_id = begin_operation(project_id, user.id, project.name, "static_repair")
        runs[project_id] = {
            "status": "running",
            "stage": "Test and Fix"
        }

    background.add_task(
        execute_repair,
        project_id,
        owner_id,
        prompt,
        source,
        history_id,
    )

    return {
        "status": "running",
        "project_id": project_id
    }

register_cloud_routes(app, extract_generated_files, run_lock, runs)

register_activity_routes(app)

from .account_routes import register_account_routes
register_account_routes(app)

register_password_recovery_routes(app)
