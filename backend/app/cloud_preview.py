"""Private E2B ingress. Browser gets a short-lived capability, never provider tokens."""
import hmac
import os
import re
import secrets
import threading
import time
from urllib.parse import urlsplit

import httpx
from fastapi import Request
from fastapi.responses import Response
from sqlalchemy.orm import Session

from .database import engine

MAX_BODY = 64_000
MAX_RESPONSE = 2_000_000
PREFIX = "/api/cloud-preview/"
ASSETS = {
    "bundle.js": "application/javascript",
    "bootstrap.js": "application/javascript",
    "bundle.css": "text/css; charset=utf-8",
}
HTML = b'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>DevRely Preview</title><link rel="stylesheet" href="./bundle.css"></head><body><div id="root"></div><script src="./bootstrap.js"></script><script src="./bundle.js"></script></body></html>'
_grants = {}
_lock = threading.Lock()


def issue(job_id, connection, expires):
    """Store the provider credential only in RAM; restart invalidates preview."""
    if not re.fullmatch(r"3000-[a-z0-9-]+\.e2b\.app", connection.get("host", "")):
        raise ValueError("Unexpected E2B host")
    if not connection.get("access_token"):
        raise ValueError("Missing E2B ingress token")
    token = secrets.token_urlsafe(32)
    with _lock:
        for old_id, value in list(_grants.items()):
            if value["expires"] <= time.time():
                _grants.pop(old_id, None)
        _grants[job_id] = {**connection, "token": token, "expires": expires}
    return f"{PREFIX}{job_id}/{token}/"


def revoke(job_id):
    with _lock:
        _grants.pop(job_id, None)


def _get_grant(job_id, token):
    if not re.fullmatch(r"[0-9a-f]{32}",job_id) or not re.fullmatch(r"[A-Za-z0-9_-]{43}",token):
        return None
    with _lock:
        grant = _grants.get(job_id)
        if not grant:
            return None
        if grant["expires"] <= time.time():
            _grants.pop(job_id, None)
            return None
        if not hmac.compare_digest(grant["token"], token):
            return None
        return dict(grant)


def register_preview_proxy(app, CloudJob, Project, digest):
    @app.api_route("/api/cloud-preview/{job_id}/{token}/{path:path}",
                   methods=["GET","HEAD","OPTIONS","POST","PUT","PATCH","DELETE"],
                   include_in_schema=False)
    async def preview_proxy(job_id: str, token: str, path: str, request: Request):
        grant = _get_grant(job_id, token)
        if not grant:
            return Response("Preview unavailable or expired", status_code=404,
                            media_type="text/plain", headers={"Content-Security-Policy":"sandbox; default-src 'none'"})
        with Session(engine) as db:
            row=db.get(CloudJob,job_id)
            project=db.get(Project,row.project_id) if row else None
            if (not row or row.kind!="preview" or row.status!="ready" or row.expires_at<=time.time()
                or not project or project.owner_id!=row.owner_id
                or digest(project.generated_code)!=row.digest):
                return Response("Preview unavailable or expired", status_code=404, media_type="text/plain")
        origin = os.getenv("RENDER_EXTERNAL_URL", "https://devrely-public-demo.onrender.com").rstrip("/")
        parsed = urlsplit(origin)
        if parsed.scheme!="https" or not parsed.hostname or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment:
            return Response("Preview origin is not configured",status_code=503,media_type="text/plain")
        prefix = f"{origin}{PREFIX}{job_id}/{token}/"
        # CSP sandbox, in addition to the iframe sandbox, protects even direct navigation.
        headers = {
            "Content-Security-Policy": (
                "sandbox allow-scripts allow-forms; default-src 'none'; "
                f"script-src {prefix}; style-src {prefix} 'unsafe-inline'; "
                f"connect-src {prefix}; img-src {prefix} data:; font-src {prefix} data:; "
                "base-uri 'none'; frame-src 'none'; object-src 'none'; form-action 'none'; frame-ancestors 'self'"
            ),
            "Access-Control-Allow-Origin":"null",
            "Access-Control-Allow-Methods":"GET, HEAD, POST, PUT, PATCH, DELETE, OPTIONS",
            "Access-Control-Allow-Headers":"content-type",
            "Cache-Control":"no-store",
            "Referrer-Policy":"no-referrer",
            "X-Content-Type-Options":"nosniff",
        }
        def answer(body=b"", status=200, mime="text/plain"):
            return Response(body, status_code=status, media_type=mime, headers=headers)
        method = request.method
        is_api = bool(re.fullmatch(r"__api/[A-Za-z0-9_.~/-]{1,500}", path)) and not any(x in ("..",".","") for x in path.split("/"))
        if not (path in ("","index.html") or path in ASSETS or is_api):
            return answer(b"Unknown preview route",404)
        if method=="OPTIONS":
            return answer(status=204)
        if not is_api and method not in ("GET","HEAD"):
            return answer(b"Method not allowed",405)
        if path in ("","index.html"):
            return answer(HTML if method!="HEAD" else b"", mime="text/html; charset=utf-8")
        body = await request.body()
        if len(body)>MAX_BODY or len(request.url.query)>2000:
            return answer(b"Request too large",413)
        # Authoritative host comes only from E2B, not the caller or untrusted app response.
        url = f"https://{grant['host']}/{path}"
        if request.url.query:
            url += "?"+request.url.query
        upstream_headers = {"e2b-traffic-access-token":grant["access_token"], "Accept-Encoding":"identity",
                            "Accept":"application/json" if is_api else "*/*"}
        if is_api and method in ("POST","PUT","PATCH","DELETE"):
            upstream_headers["Content-Type"]="application/json"
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(12.0),follow_redirects=False,trust_env=False) as client:
                async with client.stream(method,url,content=body or None,headers=upstream_headers) as upstream:
                    if 300 <= upstream.status_code < 400:
                        return answer(b"Preview redirects are not allowed",502)
                    chunks=[]; size=0
                    async for chunk in upstream.aiter_bytes(chunk_size=64_000):
                        size += len(chunk)
                        if size > MAX_RESPONSE:
                            return answer(b"Preview response too large",502)
                        chunks.append(chunk)
                    data=b"".join(chunks)
                    mime=ASSETS[path] if not is_api else ("application/json" if upstream.headers.get("content-type","").startswith("application/json") else "text/plain")
                    return answer(data,upstream.status_code,mime)
        except httpx.HTTPError:
            return answer(b"Temporary preview server unavailable",502)
