"""Owner-scoped cloud job states, real E2B verification and repair."""
import hashlib
import json
import logging
import re
import time
import uuid

from fastapi import BackgroundTasks, Depends, HTTPException
from sqlalchemy import Float, Integer, String, Text, select
from sqlalchemy.orm import Mapped, Session, mapped_column
from .database import Base, engine, get_db
from .models import Project, User
from .security import current_user
from .cloud_limits import consume, db_gate, ai_ready, sandbox_ready
from .cloud_executor import (CloudExecutionError, checked_files, has_frontend, create_box,
    prepare, report_for, launch_preview, delete_box, delete_by_id, TTL_MINUTES)
from .activity_history import begin_operation, finish_operation
from .cloud_preview import issue, revoke, register_preview_proxy
from .agent_monitor import agent_session
from .agents import ask_agent, clean_code, validate_source

log=logging.getLogger("devrely.cloud_jobs")
ACTIVE={"queued","running","starting","ready","stopping"}
class CloudJob(Base):
    __tablename__="devrely_cloud_jobs"
    id: Mapped[str]=mapped_column(String(32),primary_key=True)
    owner_id: Mapped[int]=mapped_column(Integer,index=True)
    project_id: Mapped[int]=mapped_column(Integer,index=True)
    kind: Mapped[str]=mapped_column(String(32),index=True)
    status: Mapped[str]=mapped_column(String(24))
    digest: Mapped[str]=mapped_column(String(64))
    created_at: Mapped[float]=mapped_column(Float,index=True)
    expires_at: Mapped[float]=mapped_column(Float)
    sandbox_id: Mapped[str]=mapped_column(String(128),default="")
    operation_id: Mapped[str|None]=mapped_column(String(32),nullable=True)
    data: Mapped[str]=mapped_column(Text,default="{}")

def digest(source):
    return hashlib.sha256((source or "").encode()).hexdigest()

def latest(db,project,kind):
    return db.scalar(select(CloudJob).where(CloudJob.project_id==project.id,
        CloudJob.owner_id==project.owner_id,CloudJob.kind==kind)
        .order_by(CloudJob.created_at.desc()).limit(1))

def busy_cloud(db,project=None):
    q=select(CloudJob.id).where(CloudJob.status.in_(ACTIVE),CloudJob.expires_at>time.time())
    if project is not None:
        q=q.where(CloudJob.project_id==project.id,CloudJob.owner_id==project.owner_id)
    return db.scalar(q.limit(1)) is not None

def payload(db, project, kind):
    row=latest(db,project,kind)
    if not row:
        return {"status":"not_started","worker_online":sandbox_ready()}
    status=row.status
    data=json.loads(row.data or "{}")
    stale=row.digest!=digest(project.generated_code)
    if status in ACTIVE and row.expires_at<=time.time():
        status="expired" if kind=="preview" else "error"
        data={"message":"Temporary cloud session expired.", "error":"Cloud job timed out."} if kind!="preview" else {"message":"Preview expired. Start a new preview."}
        row.status=status
        row.data=json.dumps(data)
        op=row.operation_id
        db.commit()
        finish_operation(op,status,"Temporary cloud session expired")
    if status!="ready" or stale or kind!="preview":
        data.pop("url",None)
    return {**data,"status":status,"stale":stale,"worker_online":sandbox_ready(),"expires_at":row.expires_at}

def save_state(job_id,status,data=None,sandbox_id=None,digest_value=None,expires=None,allow_stopping=False):
    with Session(bind=engine) as db:
        job=db.get(CloudJob,job_id)
        if not job or job.status not in ACTIVE or (job.status=="stopping" and not allow_stopping):
            return False
        if job.expires_at<=time.time() and status not in {"error","stopped","expired"}:
            return False
        job.status=status
        if data is not None: job.data=json.dumps(data)
        if sandbox_id is not None: job.sandbox_id=str(sandbox_id)[:128]
        if digest_value is not None: job.digest=digest_value
        if expires is not None: job.expires_at=expires
        op=job.operation_id
        db.commit()
    if status not in ACTIVE:
        report=(data or {}).get("report",{})
        counts={k:int(report.get(k,0)) for k in ("total","passed","failed")}
        detail=f"{counts['passed']} of {counts['total']} checks passed" if counts["total"] else ("Cloud job "+status)
        finish_operation(op,status,detail,counts or None)
    return True

def recover_cloud_jobs():
    # Ready previews may survive a Render restart until signed URL/provider TTL.
    # Queued work cannot be resumed. Reap known temporary sandboxes best effort.
    with Session(bind=engine) as db:
        rows=db.scalars(select(CloudJob).where(CloudJob.status.in_(["queued","running","starting","stopping","ready"]))).all()
        for row in rows:
            row.status="error"
            row.data=json.dumps({"error":"Cloud job interrupted by service restart; start a new job.",
                                 "message":"Cloud job interrupted. Existing code is preserved."})
        db.commit()
        ids=[(r.operation_id,r.sandbox_id) for r in rows]
    for op,sid in ids:
        finish_operation(op,"interrupted","Cloud job interrupted by service restart")
        # TTL also applies if the provider API is unavailable; avoid delaying server boot.

def serialize(files):
    return "\n\n".join(f"FILE: {name}\n```\n{code}\n```" for name,code in files.items())

@agent_session
def repair_candidate(project_id,owner_id,prompt,files,report):
    failures=[r for r in report.get("results",[]) if r.get("status")=="failed"]
    if not failures: raise CloudExecutionError("No current failed checks to repair.")
    failure=failures[0]
    filename=failure.get("file")
    if filename=="frontend":
        # Bundle log may point to an exact existing source file; otherwise prefer App.
        match=re.search(r"(src/[A-Za-z0-9_.\-/]+\.(?:jsx|tsx|js|ts|css)):",failure.get("message",""))
        filename="frontend/"+match.group(1) if match and "frontend/"+match.group(1) in files else "frontend/src/App.jsx"
    if filename not in files:
        raise CloudExecutionError("Cannot identify a source file to repair.")
    source=files[filename]
    candidate=clean_code(ask_agent(f"Coder Runtime Repair - {filename}",
        "Return only the complete corrected file, not a diff. Fix the reported test/build error. Preserve existing API contracts. Do not add unbundled libraries.",
        f"Request: {prompt}\nFile: {filename}\nFailure: {failure.get('message','')}\nSource:\n{source}",3000))
    validate_source(filename,candidate)
    if candidate.strip()==source.strip() or re.search(r"^FILE:[ \t]*",candidate,re.M):
        raise CloudExecutionError("Repair did not generate a valid changed file. Existing code is preserved.")
    return {**files,filename:candidate}

def execute_job(job_id,project_id,owner_id,prompt,source,files,kind,old_report,run_lock,runs):
    box=None
    keep=False
    stage="job initialization"
    try:
        if not save_state(job_id,"starting" if kind=="preview" else "running",{"message":"Preparing isolated cloud sandbox"}):
            return
        candidate=repair_candidate(project_id,owner_id,prompt,files,old_report) if kind=="runtime-fix" else files
        provision_start=time.time()
        stage="sandbox creation"
        box=create_box()
        stage="runtime preparation"
        if not save_state(job_id,"starting" if kind=="preview" else "running",{"message":"Preparing preinstalled E2B runtime"},sandbox_id=box.sandbox_id):
            return
        prepare(box,candidate)
        if kind=="preview":
            # Account for provisioning/build time and the provider hard deadline.
            remaining=max(0,int(provision_start+TTL_MINUTES*60-time.time()-60))
            stage="preview startup"
            connection=launch_preview(box,remaining_seconds=remaining)
            expires=min(time.time()+min(290,remaining-5),provision_start+TTL_MINUTES*60-5)
            url=issue(job_id,connection,expires)
            keep=save_state(job_id,"ready",{"message":"Preview ready. Temporary browser link expires within five minutes.","url":url},
                            expires=expires)
            if keep:
                # "ready" remains an active operation; finish it only on stop/expiry.
                with Session(bind=engine) as db:
                    op=db.get(CloudJob,job_id).operation_id
                finish_operation(op,"ready","Temporary application preview is ready")
            return
        stage="sandbox checks"
        report=report_for(box,candidate)
        if kind=="sandbox":
            save_state(job_id,report["status"],{"report":report,"error":None})
            return
        if report["status"]!="passed":
            save_state(job_id,"failed",{"message":"Corrected candidate did not pass all available checks. Original code preserved.","report":report,"saved":False})
            return
        repaired=serialize(candidate)
        with run_lock, Session(bind=engine) as db:
            project=db.get(Project,project_id)
            job=db.get(CloudJob,job_id)
            if not project or project.owner_id!=owner_id or digest(project.generated_code)!=digest(source) or not job or job.status!="running" or job.expires_at<=time.time():
                raise CloudExecutionError("Saved source changed; repair was not applied.")
            project.generated_code=repaired
            project.status="review"
            project.test_report="Runtime repair changed source and passed available cloud sandbox checks. Full application behavior is not guaranteed."
            # Record the verification of the new exact source version.
            db.add(CloudJob(id=uuid.uuid4().hex,project_id=project_id,owner_id=owner_id,kind="sandbox",
                status="passed",digest=digest(repaired),created_at=time.time(),expires_at=time.time(),
                data=json.dumps({"report":report}),sandbox_id="",operation_id=None))
            db.commit()
            runs.pop(project_id,None)
        save_state(job_id,"passed",{"message":"Corrected source passed the available sandbox checks.","saved":True,"attempt":1},
                   digest_value=digest(repaired))
    except CloudExecutionError as exc:
        message=str(exc)[:3500]
        save_state(job_id,"failed" if kind=="runtime-fix" else "error",{"error":message,"message":message,"saved":False},allow_stopping=True)
    except Exception as exc:
        log.warning("E2B job %s failed at %s (%s)",kind,stage,type(exc).__name__)
        msg=f"E2B {stage} failed: {type(exc).__name__}. Check E2B dashboard, template, free credits and API credentials. Saved files are unchanged."
        save_state(job_id,"failed" if kind=="runtime-fix" else "error",{"error":msg,"message":msg,"saved":False},allow_stopping=True)
    finally:
        if not keep:
            revoke(job_id)
            delete_box(box)
            # If stop was requested during provisioning, report completed stop.
            with Session(bind=engine) as db:
                row=db.get(CloudJob,job_id)
                stopping=row is not None and row.status=="stopping"
            if stopping: save_state(job_id,"stopped",{"message":"Preview stopped."},allow_stopping=True)

def stop_job(job_id,sandbox_id):
    revoke(job_id)
    try:
        if sandbox_id: delete_by_id(sandbox_id)
        else: return  # provisioner sees stopping and deletes its sandbox
        save_state(job_id,"stopped",{"message":"Preview stopped."},allow_stopping=True)
    except CloudExecutionError as exc:
        save_state(job_id,"stopping",{"message":str(exc)},allow_stopping=True)

def register_cloud_routes(app,extract_files,run_lock,runs):
    register_preview_proxy(app,CloudJob,Project,digest)
    def owned(db,user,project_id):
        p=db.get(Project,project_id)
        if not p or p.owner_id!=user.id: raise HTTPException(404,"Project not found")
        return p
    def start(kind,project_id,background,db,user):
        with run_lock:
            db_gate(db)
            p=owned(db,user,project_id)
            if p.status=="running" or busy_cloud(db):
                raise HTTPException(409,"A cloud sandbox or this workflow is busy. Stop the active preview or wait.")
            if not sandbox_ready(): raise HTTPException(503,"E2B API key and trial-only flag are not configured in Render.")
            if kind=="runtime-fix" and db.scalar(select(Project.id).where(Project.status=="running").limit(1)) is not None:
                raise HTTPException(409,"Wait for the current AI workflow to finish.")
            if kind=="runtime-fix" and not ai_ready(): raise HTTPException(503,"Groq API key is not configured in Render.")
            if not p.generated_code: raise HTTPException(400,"Generate or import source code first.")
            try: files=checked_files(extract_files(p.generated_code))
            except CloudExecutionError as exc: raise HTTPException(400,str(exc)) from exc
            old={}
            if kind in {"preview","runtime-fix"}:
                test=latest(db,p,"sandbox")
                if not test or test.digest!=digest(p.generated_code):
                    raise HTTPException(409,"Run sandbox tests on the current saved source first.")
                if kind=="preview":
                    if test.status!="passed": raise HTTPException(409,"Available sandbox checks must pass first.")
                    if "backend/main.py" not in files or not has_frontend(files):
                        raise HTTPException(400,"Live preview supports React + FastAPI projects with the bundled runtime.")
                else:
                    if test.status!="failed": raise HTTPException(409,"No failed current sandbox checks to repair.")
                    old=json.loads(test.data).get("report",{})
                    consume(db,user.id,"ai_operation")
            consume(db,user.id,"sandbox")
            job_id=uuid.uuid4().hex
            now=time.time()
            db.add(CloudJob(id=job_id,owner_id=user.id,project_id=p.id,kind=kind,status="queued",
                  digest=digest(p.generated_code),created_at=now,expires_at=now+TTL_MINUTES*60+120,
                  data="{}",sandbox_id="",operation_id=None))
            source,prompt,owner,name=p.generated_code,p.prompt,user.id,p.name
            db.commit()
            op=begin_operation(project_id,owner,name,{"sandbox":"sandbox","preview":"preview","runtime-fix":"runtime_repair"}[kind])
            row=db.get(CloudJob,job_id)
            row.operation_id=op
            db.commit()
            background.add_task(execute_job,job_id,project_id,owner,prompt,source,files,kind,old,run_lock,runs)
            return {"status":"queued","worker_online":True}
    @app.post("/api/projects/{project_id}/sandbox-test")
    def sandbox_start(project_id:int,background:BackgroundTasks,db:Session=Depends(get_db),user:User=Depends(current_user)):
        return start("sandbox",project_id,background,db,user)
    @app.get("/api/projects/{project_id}/sandbox-test")
    def sandbox_status(project_id:int,db:Session=Depends(get_db),user:User=Depends(current_user)):
        return payload(db,owned(db,user,project_id),"sandbox")
    @app.post("/api/projects/{project_id}/runtime-fix")
    def repair_start(project_id:int,background:BackgroundTasks,db:Session=Depends(get_db),user:User=Depends(current_user)):
        return start("runtime-fix",project_id,background,db,user)
    @app.get("/api/projects/{project_id}/runtime-fix")
    def repair_status(project_id:int,db:Session=Depends(get_db),user:User=Depends(current_user)):
        return payload(db,owned(db,user,project_id),"runtime-fix")
    @app.post("/api/projects/{project_id}/preview")
    def preview_start(project_id:int,background:BackgroundTasks,db:Session=Depends(get_db),user:User=Depends(current_user)):
        return start("preview",project_id,background,db,user)
    @app.get("/api/projects/{project_id}/preview")
    def preview_status(project_id:int,db:Session=Depends(get_db),user:User=Depends(current_user)):
        return payload(db,owned(db,user,project_id),"preview")
    @app.delete("/api/projects/{project_id}/preview")
    def preview_stop(project_id:int,background:BackgroundTasks,db:Session=Depends(get_db),user:User=Depends(current_user)):
        with run_lock:
            p=owned(db,user,project_id)
            row=latest(db,p,"preview")
            if row and row.status in ACTIVE and row.expires_at>time.time():
                job_id,sid=row.id,row.sandbox_id
                row.status="stopping"
                row.data=json.dumps({"message":"Stopping temporary preview"})
                db.commit()
                background.add_task(stop_job,job_id,sid)
                return {"status":"stopping","worker_online":sandbox_ready()}
            return payload(db,p,"preview")
