"""FastAPI entry: landing, jobs API, status and report pages."""

from __future__ import annotations

import re
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, EmailStr, Field

from reelscan.config import Settings
from reelscan.providers.base import VideoSource
from reelscan.web.db import connect, init_db
from reelscan.web.jobs import JobStore, RateLimitExceeded
from reelscan.web.worker import WorkerPool

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
INSTAGRAM_URL = re.compile(
    r"^https?://(www\.)?instagram\.com/(reel|p|tv)/[A-Za-z0-9_-]+/?(\?.*)?$",
    re.IGNORECASE,
)
MAX_UPLOAD_BYTES = 200 * 1024 * 1024
ALLOWED_SUFFIXES = {".mp4", ".mov"}


class JobCreate(BaseModel):
    url: str = Field(min_length=8, max_length=500)
    email: EmailStr


def _client_ip(request: Request) -> str | None:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip() or None
    if request.client:
        return request.client.host
    return None


def create_app(
    settings: Settings | None = None,
    *,
    source: VideoSource | None = None,
    speech_model=None,
    client=None,
    fake_analysis_path: Path | None = None,
    workers: int | None = None,
    db_path: Path | None = None,
) -> FastAPI:
    settings = settings or Settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    (settings.data_dir / "reports").mkdir(parents=True, exist_ok=True)
    (settings.data_dir / "uploads").mkdir(parents=True, exist_ok=True)
    (settings.data_dir / "covers").mkdir(parents=True, exist_ok=True)

    conn = connect(db_path or (settings.data_dir / "reelscan.sqlite3"))
    init_db(conn)
    store = JobStore(conn)
    pool = WorkerPool(
        store,
        settings,
        source=source,
        speech_model=speech_model,
        client=client,
        fake_analysis_path=fake_analysis_path,
        workers=workers,
    )
    templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        pool.bootstrap()
        pool.start()
        yield
        conn.close()

    app = FastAPI(title="Reel Breakdown", lifespan=lifespan)
    app.state.settings = settings
    app.state.store = store
    app.state.pool = pool

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/", response_class=HTMLResponse)
    def landing(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(request, "landing.html")

    @app.get("/s/{job_id}", response_class=HTMLResponse)
    def status_page(request: Request, job_id: str) -> HTMLResponse:
        if store.get_job(job_id) is None:
            raise HTTPException(status_code=404, detail="job not found")
        return templates.TemplateResponse(request, "status.html", {"job_id": job_id})

    @app.post("/api/jobs", status_code=202)
    def create_job(body: JobCreate, request: Request) -> JSONResponse:
        url = body.url.strip()
        if not INSTAGRAM_URL.match(url):
            raise HTTPException(
                status_code=422,
                detail="url must be a public Instagram /reel/, /p/ or /tv/ link",
            )
        email = str(body.email).lower()
        ip = _client_ip(request)
        try:
            job = store.create_job(email=email, url=url, source_kind="url", source_path=None, ip=ip)
        except RateLimitExceeded as exc:
            raise HTTPException(status_code=429, detail=str(exc)) from exc
        pool.enqueue(job.id)
        return JSONResponse({"job_id": job.id}, status_code=202)

    @app.post("/api/jobs/upload", status_code=202)
    async def upload_job(
        request: Request,
        email: Annotated[EmailStr, Form()],
        file: Annotated[UploadFile, File()],
    ) -> JSONResponse:
        email_s = str(email).lower()
        name = file.filename or "upload.mp4"
        suffix = Path(name).suffix.lower()
        if suffix not in ALLOWED_SUFFIXES:
            raise HTTPException(status_code=422, detail="file must be an mp4 or mov")
        data = await file.read()
        if not data:
            raise HTTPException(status_code=422, detail="empty upload")
        if len(data) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=422, detail="file must be 200 MB or smaller")
        ip = _client_ip(request)
        url = f"upload:{name}"
        try:
            job = store.create_job(
                email=email_s, url=url, source_kind="upload", source_path=None, ip=ip
            )
        except RateLimitExceeded as exc:
            raise HTTPException(status_code=429, detail=str(exc)) from exc
        dest = settings.data_dir / "uploads" / f"{job.id}{suffix}"
        dest.write_bytes(data)
        store.set_source_path(job.id, dest)
        pool.enqueue(job.id)
        return JSONResponse({"job_id": job.id}, status_code=202)

    @app.get("/api/jobs/{job_id}")
    def get_job(job_id: str) -> dict:
        job = store.get_job(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="job not found")
        payload: dict = {
            "status": job.status,
            "stage": job.stage,
            "progress": job.progress,
        }
        if job.status == "done":
            payload["report_url"] = f"/r/{job.report_id}"
        if job.error:
            payload["error"] = job.error
        return payload

    @app.get("/r/{report_id}")
    def get_report(report_id: str) -> FileResponse:
        path = settings.data_dir / "reports" / f"{report_id}.html"
        if not path.is_file():
            raise HTTPException(status_code=404, detail="report not found")
        return FileResponse(path, media_type="text/html; charset=utf-8")

    return app


def __getattr__(name: str):
    """Lazy default app for `uvicorn reelscan.web.app:app`."""
    if name == "app":
        return create_app()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
