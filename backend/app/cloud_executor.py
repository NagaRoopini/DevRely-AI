"""E2B-only generated code execution. No generated code runs in Render."""
import json
import logging
import os
import re
import time
from pathlib import Path

log = logging.getLogger("devrely.cloud_executor")
ROOT = "/tmp/devrely"
PYTHON = "python3"
HELPERS = Path(__file__).with_name("cloud_runner")
TTL_MINUTES=10
RUNNER_FILES = ("unpack.py","runner.py","runtime_probe.py","build.mjs","bootstrap.js","preview_server.py")

class CloudExecutionError(RuntimeError):
    pass

def checked_files(files):
    if not isinstance(files,dict) or not 0 < len(files) <= 50:
        raise CloudExecutionError("Use 1–50 text source files.")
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

def provider():
    from e2b import Sandbox
    return Sandbox

def delete_box(box):
    if box is None: return
    try: box.kill()
    except Exception: log.warning("E2B sandbox cleanup request failed; provider TTL still applies.")

def delete_by_id(sandbox_id):
    if not sandbox_id:
        return
    try:
        # Kill by ID without reconnecting (reconnect can extend lifetime).
        provider().kill(sandbox_id)
    except Exception as exc:
        raise CloudExecutionError("Could not confirm sandbox stop. Its provider TTL remains active.") from exc

def execute(box, cmd, timeout, check=True):
    from e2b import CommandExitException
    wrapped = f"({cmd}) >/tmp/devrely-command.log 2>&1; r=$?; tail -c 12000 /tmp/devrely-command.log; exit $r"
    try:
        out=box.commands.run(wrapped, timeout=timeout)
    except CommandExitException as exc:
        out=exc
    msg=str(out.stdout or "")[-12000:]
    if check and out.exit_code!=0:
        raise CloudExecutionError(msg[-3500:] or "Sandbox command failed.")
    return int(out.exit_code),msg

def create_box():
    if os.getenv("E2B_TRIAL_ONLY") != "true":
        raise CloudExecutionError("Confirm E2B trial-only billing before enabling cloud execution.")
    template=os.getenv("E2B_TEMPLATE","devrely-runtime-v1").strip()
    if template != "devrely-runtime-v1":
        raise CloudExecutionError("Build the trusted devrely-runtime-v1 template first.")
    # No dependency downloads or user-provided install scripts inside live jobs.
    box=provider().create(template=template, timeout=TTL_MINUTES*60,
        api_key=os.environ["E2B_API_KEY"].strip(),
        allow_internet_access=False, network={"allow_public_traffic":False},
        envs={"PYTHONPATH":"/home/user/devrely-python",
              "PYTHONDONTWRITEBYTECODE":"1","PYTHONUNBUFFERED":"1"})
    if not box.traffic_access_token:
        delete_box(box)
        raise CloudExecutionError("E2B privacy configuration failed: no traffic access token.")
    return box

def prepare(box,files):
    checked_files(files)
    execute(box,"mkdir -p /tmp/devrely/toolchain /tmp/devrely/source",15)
    if "backend/main.py" in files:
        execute(box,f"{PYTHON} -c 'import fastapi, uvicorn, pydantic, sqlalchemy, httpx'",15)
    if has_frontend(files):
        execute(box,"ln -s /home/user/devrely-node/node_modules /tmp/devrely/toolchain/node_modules && node -e 'require(\"/home/user/devrely-node/node_modules/esbuild\")'",20)
    for name in RUNNER_FILES:
        box.files.write(f"{ROOT}/toolchain/{name}", (HELPERS/name).read_bytes())
    box.files.write(f"{ROOT}/source.json",json.dumps(files))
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
        report["coverage"] += " · React bundle build"
    report["total"]=len(report["results"])
    report["passed"]=sum(r["status"]=="passed" for r in report["results"])
    report["failed"]=report["total"]-report["passed"]
    report["status"]="no_tests" if not report["total"] else "failed" if report["failed"] else "passed"
    return report

def launch_preview(box, remaining_seconds=300):
    execute(box,f"node {ROOT}/toolchain/build.mjs >/tmp/devrely/build.log 2>&1 || (tail -c 3500 /tmp/devrely/build.log; exit 1)",45)
    # A background command terminated automatically when the sandbox hits its TTL.
    box.commands.run(f"{PYTHON} {ROOT}/toolchain/preview_server.py >/tmp/devrely/preview.log 2>&1",
                     background=True,timeout=0)
    execute(box,"for i in $(seq 1 35); do curl -fsS --max-time 1 http://127.0.0.1:3000/__ready >/dev/null && exit 0; sleep 1; done; tail -c 2000 /tmp/devrely/backend.log /tmp/devrely/preview.log; exit 1",45)
    if remaining_seconds < 30:
        raise CloudExecutionError("Not enough sandbox lifetime remains for a preview. Retry later.")
    host=str(box.get_host(3000))
    if not re.fullmatch(r"3000-[a-z0-9-]+\.e2b\.app",host):
        raise CloudExecutionError("Provider returned an invalid preview hostname.")
    return {"host":host, "access_token":box.traffic_access_token}
