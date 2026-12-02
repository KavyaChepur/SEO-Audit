"""HTTP API + a one-page web UI.

POST /api/audit  {"url": "...", "max_pages": 25, "include_actions": true}  -> audit JSON
Every error uses one envelope: {"error": {"code": "...", "message": "..."}}
  422  bad request body or unusable URL (empty, ftp://, credentials, unknown host)
  400  URL points at a private / local network (blocked for safety)
  502  the site could not be audited (unreachable, start page 4xx/5xx, not HTML, robots.txt forbids,
       start page redirects to another site such as a login page)
"""
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from . import config
from .audit import run_audit
from .crawler import SiteUnreachableError
from .url_utils import InvalidURLError

app = FastAPI(title="AI Marketing Intelligence Assistant — SEO audit", version="0.1.0")
STATIC = Path(__file__).parent / "static"

# Seam for tests: they replace this with a function that injects a mock HTTP transport.
audit_runner = run_audit


class AuditRequest(BaseModel):
    url: str = Field(..., description="Website to audit, e.g. https://example.com")
    max_pages: int = Field(config.DEFAULT_MAX_PAGES, ge=1, le=config.HARD_MAX_PAGES)
    include_actions: bool = True


def _error(status: int, code: str, message: str, **extra) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message, **extra}})


@app.exception_handler(RequestValidationError)
async def _validation_error(request: Request, exc: RequestValidationError):
    problems = [{"field": ".".join(str(p) for p in e["loc"][1:]), "problem": e["msg"]} for e in exc.errors()]
    return _error(422, "invalid_request", "The request body is invalid.", details=problems)


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/api/audit")
def audit(req: AuditRequest):
    # Plain `def`: FastAPI runs it in a worker thread, so a long crawl does not block the server.
    try:
        return audit_runner(req.url, max_pages=req.max_pages, include_actions=req.include_actions)
    except InvalidURLError as exc:
        return _error(400 if exc.code == "blocked_host" else 422, exc.code, exc.message)
    except SiteUnreachableError as exc:
        return _error(502, exc.code, exc.message)
