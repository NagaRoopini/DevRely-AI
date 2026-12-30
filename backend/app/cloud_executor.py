"""Daytona-only generated code execution. No generated code runs in Render."""
import json
import logging
import os
import re
import time
from pathlib import Path
from urllib.parse import urlsplit

log = logging.getLogger("devrely.cloud_executor")
ROOT = "/tmp/devrely"
PYTHON = ROOT+"/venv/bin/python"
HELPERS = Path(__file__).with_name("cloud_runner")
TTL_MINUTES=10
RUNNER_FILES = ("unpack.py","runner.py","runtime_probe.py","build.mjs","bootstrap.js","preview_server.py")
PY_DEPS = "fastapi==0.115.12 uvicorn==0.34.2 pydantic==2.11.4 sqlalchemy==2.0.40 httpx==0.28.1"
JS_DEPS = "react@18.3.1 react-dom@18.3.1 esbuild@0.25 axios@1 lucide-react@0.468.0"

class CloudExecutionError(RuntimeError):
    pass

def checked_files(files):
    if not isinstance(files,dict) or not 0 < len(files) <= 50:
        raise CloudExecutionError("Use 1â€“50 text source files.")
    size=0
    for name, data in files.items():
        if not isinstance(name,str) or len(name)>200 or not isinstance(data,str):
            raise CloudExecutionError("Invalid source file.")
        parts=name.split("/")
        if any(not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,99}", part) or part.lower() in {"node_modules","__pycache__","venv"} for part in parts):
            raise CloudExecutionError("Unsupported file path in cloud sandbox.")
        size+=len(data.encode())
    if size>400000:
        raise CloudExecutionError("Cloud sandbox supports up to 400 KB of source.")
    return files

def has_frontend(files):
    return any("frontend/"+p in files for p in ("src/main.jsx","src/main.tsx","src/main.js","src/index.jsx","src/index.js","src/index.tsx"))

def client():
    # Import lazily; missing provider credentials never prevent the public site from loading.
    from daytona import Daytona, DaytonaConfig
    return Daytona(DaytonaConfig(api_key=os.environ["DAYTONA_API_KEY"].strip())).v0

def delete_box(box):
    if box is None: return
    try: box.delete(timeout=30)
    except Exception: log.warning("Sandbox deletion request failed; provider hard TTL still applies.")

def delete_by_id(sandbox_id):
    if not sandbox_id:
        return
    try:
        box=client().get(sandbox_id)
        box.delete(timeout=30)
    except Exception as exc:
        raise CloudExecutionError("Could not confirm sandbox stop. Its provider TTL remains active.") from exc

def execute(box, cmd, timeout, check=True):
    out=box.process.exec(cmd, timeout=timeout)
    msg=str(out.result or "")[-12000:]
    if check and out.exit_code!=0:
        raise CloudExecutionError(msg[-3500:] or "Sandbox command failed.")
    return int(out.exit_code),msg

def create_box():
    if os.getenv("DAYTONA_TRIAL_ONLY") != "true":
        raise CloudExecutionError("Confirm Daytona trial-only billing before enabling cloud execution.")
    from daytona.v0 import CreateSandboxFromSnapshotParams
    # Provider default snapshot has Python and Node. Explicit wall clock TTL
    # covers Render restart, canceled jobs, and failure to deliver delete.
    params=CreateSandboxFromSnapshotParams(language="python",public=False,
        env_vars={"PYTHONDONTWRITEBYTECODE":"1","PYTHONUNBUFFERED":"1"},
        ttl_minutes=TTL_MINUTES,auto_stop_interval=8,auto_delete_interval=0,
        queue_timeout=2)
    box=client().create(params,timeout=100)
    return box

def prepare(box,files):
    checked_files(files)
    execute(box,"mkdir -p /tmp/devrely/toolchain /tmp/devrely/source",15)
    # Install only application-owned dependencies BEFORE uploading generated source.
    # No package.json scripts or generated requirements.txt are ever executed.
    execute(box,"python -m venv --system-site-packages /tmp/devrely/venv",30)
    if "backend/main.py" in files:
        execute(box,f"{PYTHON} -m pip install --disable-pip-version-check {PY_DEPS} >/tmp/devrely/setup.log 2>&1 || (tail -c 3000 /tmp/devrely/setup.log; exit 1)",100)
    if has_frontend(files):
        execute(box,f"npm install --prefix /tmp/devrely/toolchain --ignore-scripts --no-audit --no-fund {JS_DEPS} >/tmp/devrely/npm.log 2>&1 || (tail -c 3000 /tmp/devrely/npm.log; exit 1)",100)
    # Ask the provider for additional egress blocking. Free-tier org network
    # policy may leave essential services reachable. Never grant new access.
    try: box.update_network_settings(network_block_all=True, request_timeout=10)
    except Exception: log.info("Additional block-all unavailable; provider free-tier network policy remains in effect.")
    for name in RUNNER_FILES:
        box.fs.upload_file((HELPERS/name).read_bytes(),f"{ROOT}/toolchain/{name}",timeout=20)
    box.fs.upload_file(json.dumps(files).encode(),f"{ROOT}/source.json",timeout=20)
    execute(box,f"{PYTHON} {ROOT}/toolchain/unpack.py",15)

def report_for(box,files):
    _,raw=execute(box,f"{PYTHON} {ROOT}/toolchain/runner.py",55,check=False)
    # Isolate the bounded JSON report. Generated source can influence results,
    # so this is smoke testing, not adversarial verification.
    try:
        start=raw.find('{\n  "test_type"')
        report=json.loads(raw[start:]) if start>=0 else {}
        entries=report.get("results")
        if not isinstance(entries,list) or len(entries)>60: raise ValueError()
        clean=[]
        for r in entries:
            if r.get("status") not in {"passed","failed"}: raise ValueError()
            clean.append({k:str(r.get(k,""))[:3500 if k=="message" else 240] for k in ("file","test","status","message")})
        report={"test_type":"sandbox_validation","results":clean,
                "runtime_tests_executed":bool(report.get("runtime_tests_executed")),
                "functional_tests_executed":bool(report.get("functional_tests_executed")),
                "coverage":str(report.get("coverage","Available smoke checks"))[:250]}
    except Exception as exc:
        raise CloudExecutionError("Sandbox did not return a valid bounded test report.") from exc
    if has_frontend(files):
        exit_code,build=execute(box,f"node {ROOT}/toolchain/build.mjs >/tmp/devrely/build.log 2>&1; r=$?; tail -c 3500 /tmp/devrely/build.log; exit $r",45,check=False)
        report["results"].append({"file":"frontend","test":"react_build","status":"passed" if exit_code==0 else "failed",
                                  "message": "React bundle built successfully" if exit_code==0 else build or "React build failed"})
        report["coverage"] += " Â· React bundle build"
    report["total"]=len(report["results"])
    report["passed"]=sum(r["status"]=="passed" for r in report["results"])
    report["failed"]=report["total"]-report["passed"]
    report["status"]="no_tests" if not report["total"] else "failed" if report["failed"] else "passed"
    return report

def launch_preview(box, remaining_seconds=300):
    execute(box,f"node {ROOT}/toolchain/build.mjs >/tmp/devrely/build.log 2>&1 || (tail -c 3500 /tmp/devrely/build.log; exit 1)",45)
    # Detached process is constrained by provider TTL even if the app restarts.
    execute(box,f"nohup {PYTHON} {ROOT}/toolchain/preview_server.py </dev/null >/tmp/devrely/preview.log 2>&1 &",10)
    execute(box,"for i in $(seq 1 35); do curl -fsS --max-time 1 http://127.0.0.1:3000/__ready >/dev/null && exit 0; sleep 1; done; tail -c 2000 /tmp/devrely/backend.log /tmp/devrely/preview.log; exit 1",45)
    # This URL comes only from Daytona, never from generated source.
    if remaining_seconds < 30:
        raise CloudExecutionError("Not enough sandbox lifetime remains for a preview. Retry later.")
    signed=box.create_signed_preview_url(3000,expires_in_seconds=min(300,remaining_seconds))
    url=str(signed.url)
    parsed=urlsplit(url)
    if parsed.scheme!="https" or not parsed.hostname or parsed.username or parsed.password or parsed.port not in (None,443):
        raise CloudExecutionError("Provider returned an invalid preview URL.")
    return url

