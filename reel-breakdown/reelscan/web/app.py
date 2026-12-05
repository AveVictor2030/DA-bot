"""FastAPI entry: landing, jobs API, status and report pages."""

from __future__ import annotations

import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, EmailStr, Field

from reelscan.config import Settings
from reelscan.providers.apify import ApifyInstagram, normalize_instagram_url
from reelscan.providers.base import FetchError, VideoSource
from reelscan.web.db import connect, init_db
from reelscan.web.jobs import JobNotFound, JobStore, RateLimitExceeded
from reelscan.web.worker import WorkerPool

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
MAX_UPLOAD_BYTES = 200 * 1024 * 1024
ALLOWED_SUFFIXES = {".mp4", ".mov"}
CHUNK_SIZE = 1024 * 1024


class JobCreate(BaseModel):
    url: str = Field(min_length=8, max_length=500)
    email: EmailStr


def _client_ip(request: Request, settings: Settings) -> str | None:
    if settings.trust_proxy:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            return forwarded.split(",")[0].strip() or None
    if request.client:
        return request.client.host
    return None


async def _stream_upload(file: UploadFile, dest: Path) -> int:
    size = 0
    try:
        with dest.open("wb") as out:
            while True:
                chunk = await file.read(CHUNK_SIZE)
                if not chunk:
                    break
                size += len(chunk)
                if size > MAX_UPLOAD_BYTES:
                    raise HTTPException(status_code=413, detail="file must be 200 MB or smaller")
                out.write(chunk)
    except HTTPException:
        dest.unlink(missing_ok=True)
        raise
    except Exception:
        dest.unlink(missing_ok=True)
        raise
    if size == 0:
        dest.unlink(missing_ok=True)
        raise HTTPException(status_code=422, detail="empty upload")
    return size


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
    (settings.data_dir / "downloads").mkdir(parents=True, exist_ok=True)

    if source is None and settings.apify_token:
        source = ApifyInstagram(settings, download_dir=settings.data_dir / "downloads")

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
        try:
            url = normalize_instagram_url(body.url)
        except FetchError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        email = str(body.email).lower()
        ip = _client_ip(request, settings)
        try:
            job = store.create_job(email=email, url=url, source_kind="url", source_path=None, ip=ip)
        except RateLimitExceeded as exc:
            raise HTTPException(status_code=429, detail=str(exc)) from exc
        pool.enqueue(job.id)
        return JSONResponse({"job_id": job.id}, status_code=202)

    @app.post("/api/jobs/upload", status_code=202)
    async def upload_job(
        request: Request,
        file: Annotated[UploadFile, File()],
        email: Annotated[EmailStr | None, Form()] = None,
        retry_of: Annotated[str | None, Form()] = None,
    ) -> JSONResponse:
        name = file.filename or "upload.mp4"
        suffix = Path(name).suffix.lower()
        if suffix not in ALLOWED_SUFFIXES:
            raise HTTPException(status_code=422, detail="file must be an mp4 or mov")
        ip = _client_ip(request, settings)
        pending = settings.data_dir / "uploads" / f"pending-{secrets.token_urlsafe(8)}{suffix}"

        await _stream_upload(file, pending)

        try:
            if retry_of:
                job = store.create_retry_upload(original_job_id=retry_of, source_path=None, ip=ip)
            else:
                if email is None:
                    pending.unlink(missing_ok=True)
                    raise HTTPException(status_code=422, detail="email is required")
                email_s = str(email).lower()
                job = store.create_job(
                    email=email_s,
                    url=f"upload:{name}",
                    source_kind="upload",
                    source_path=None,
                    ip=ip,
                )
        except JobNotFound as exc:
            pending.unlink(missing_ok=True)
            raise HTTPException(status_code=404, detail="original job not found") from exc
        except RateLimitExceeded as exc:
            pending.unlink(missing_ok=True)
            raise HTTPException(status_code=429, detail=str(exc)) from exc
        except Exception:
            pending.unlink(missing_ok=True)
            raise

        dest = settings.data_dir / "uploads" / f"{job.id}{suffix}"
        pending.replace(dest)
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
