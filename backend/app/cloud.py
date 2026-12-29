"""The only cloud entry point. Serves the built UI and JSON API under one URL."""
import os
from pathlib import Path
from urllib.parse import urlsplit

# Refuse unsafe/default server settings. Never copy the Windows .env or database.
url = os.environ.get("DATABASE_URL", "")
secret = os.environ.get("JWT_SECRET", "")
invite = os.environ.get("DEMO_INVITE_CODE", "")
if url.startswith("postgres://"):
    url = "postgresql://" + url[len("postgres://"):]
if url.startswith("postgresql://"):
    url = "postgresql+psycopg://" + url[len("postgresql://"):]
if not url.startswith("postgresql+psycopg://") or not urlsplit(url).hostname:
    raise RuntimeError("Configure DATABASE_URL for a separate hosted PostgreSQL database.")
if len(secret) < 32 or secret.startswith("development-only"):
    raise RuntimeError("Configure a strong generated JWT_SECRET (32+ characters).")
if len(invite) < 12:
    raise RuntimeError("Configure DEMO_INVITE_CODE with at least 12 characters.")
# Neon requires TLS. Preserve an existing sslmode parameter, but prohibit insecure modes.
from sqlalchemy.engine import make_url
parsed = make_url(url)
if parsed.query.get("sslmode") not in (None, "require", "verify-ca", "verify-full"):
    raise RuntimeError("DATABASE_URL must require TLS.")
if "sslmode" not in parsed.query:
    parsed = parsed.set(query={**parsed.query, "sslmode": "require"})
os.environ["DATABASE_URL"] = parsed.render_as_string(hide_password=False)
os.environ.update({"DEVRELY_CLOUD_DEMO":"true", "OPENAI_API_KEY":"", "OPENAI_BASE_URL":"",
                   "CODEPILOT_ALLOWED_MODELS":"", "JWT_EXPIRE_MINUTES":"120", "CORS_ORIGINS":""})

from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from .main import app
from .cloud_guard import DemoGuard

app.add_middleware(DemoGuard)

@app.get("/projects/{project_id:int}", include_in_schema=False)
async def legacy_project_link(project_id: int):
    return RedirectResponse(f"/workspace/?project={project_id}")

website = Path(__file__).resolve().parents[1] / "public"
if not (website / "index.html").is_file():
    raise RuntimeError("Frontend static build is missing. Build the root Dockerfile.")
# Mount after all API routes: same origin, no separate client-facing backend URL.
app.mount("/", StaticFiles(directory=str(website), html=True), name="frontend")
