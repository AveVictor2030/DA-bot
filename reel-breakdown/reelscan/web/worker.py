"""In-process job worker pool."""

from __future__ import annotations

import base64
import logging
import queue
import threading
from pathlib import Path

from reelscan.config import Settings
from reelscan.pipeline.run import run
from reelscan.providers.base import FetchError, VideoSource
from reelscan.providers.localfile import LocalFile
from reelscan.report.render import load_report_json
from reelscan.web.emailer import make_email_client, public_base, send_report_email
from reelscan.web.jobs import INTERNAL_EMAIL, JobStore

log = logging.getLogger(__name__)

USER_ANALYSIS_ERROR = "We could not analyze this video. Please try again or upload the file."
USER_FETCH_ERROR = "We could not download this video. Upload the file instead."


class WorkerPool:
    def __init__(
        self,
        store: JobStore,
        settings: Settings,
        *,
        source: VideoSource | None = None,
        speech_model=None,
        client=None,
        fake_analysis_path: Path | None = None,
        workers: int | None = None,
        email_client=None,
    ):
        self.store = store
        self.settings = settings
        self.source = source
        self.speech_model = speech_model
        self.client = client
        self.fake_analysis_path = fake_analysis_path
        self.workers = settings.workers if workers is None else workers
        self.email_client = (
            email_client if email_client is not None else make_email_client(settings)
        )
        self._queue: queue.Queue[str] = queue.Queue()
        self._threads: list[threading.Thread] = []
        self._started = False

    def start(self) -> None:
        if self._started:
            return
        self._started = True
        for i in range(max(0, self.workers)):
            thread = threading.Thread(target=self._loop, name=f"reelscan-worker-{i}", daemon=True)
            thread.start()
            self._threads.append(thread)

    def enqueue(self, job_id: str) -> None:
        self._queue.put(job_id)

    def bootstrap(self) -> None:
        """Re-queue jobs left running and enqueue everything currently queued."""
        self.store.requeue_running()
        for job_id in self.store.list_queued():
            self.enqueue(job_id)

    def _loop(self) -> None:
        while True:
            job_id = self._queue.get()
            try:
                self.process(job_id)
            except Exception:
                log.exception("worker failed on job %s", job_id)
            finally:
                self._queue.task_done()

    def _managed_roots(self) -> list[Path]:
        return [
            (self.settings.data_dir / "uploads").resolve(),
            (self.settings.data_dir / "downloads").resolve(),
        ]

    def _cleanup_path(self, path: Path | None) -> None:
        if path is None:
            return
        try:
            resolved = path.resolve()
        except OSError:
            return
        if not any(resolved.is_relative_to(root) for root in self._managed_roots()):
            return
        try:
            path.unlink(missing_ok=True)
        except OSError:
            log.warning("could not delete %s", path)

    def process(self, job_id: str) -> None:
        job = self.store.claim_job(job_id)
        if job is None:
            return
        upload_path = Path(job.source_path) if job.source_path else None
        video_path: Path | None = upload_path
        try:

            def progress(stage: str, value: float) -> None:
                self.store.update_progress(job_id, stage, value)

            if job.source_kind == "upload":
                if upload_path is None or not upload_path.is_file():
                    raise FetchError("uploaded video is missing")
                source: VideoSource = LocalFile()
                target = str(upload_path)
            else:
                if self.source is None:
                    raise FetchError(USER_FETCH_ERROR)
                source = self.source
                target = job.url

            reports_dir = self.settings.data_dir / "reports"
            result = run(
                target,
                reports_dir,
                settings=self.settings,
                source=source,
                client=self.client,
                speech_model=self.speech_model,
                progress=progress,
                fake_analysis_path=self.fake_analysis_path,
                stem=job.report_id,
            )
            video_path = result.video_path or upload_path
            cover = self._save_cover(job_id, job.report_id, result.json_path)
            if cover is not None:
                self.store.set_cover_path(job_id, cover)
            self.store.mark_done(
                job_id,
                account=result.report.post.account,
                caption=result.report.post.caption,
            )
            self._email_report(job)
        except FetchError as exc:
            self.store.mark_failed(job_id, str(exc))
        except Exception:
            log.exception("analysis failed for job %s", job_id)
            self.store.mark_failed(job_id, USER_ANALYSIS_ERROR)
        finally:
            self._cleanup_path(video_path)
            if upload_path is not None and upload_path != video_path:
                self._cleanup_path(upload_path)

    def _email_report(self, job) -> None:
        if job.email == INTERNAL_EMAIL:
            return
        base = public_base(self.settings)
        report_url = f"{base}/r/{job.report_id}"
        token = self.store.get_list_token(job.email)
        inspo_url = f"{base}/inspo/{token}" if token else base
        send_report_email(
            self.email_client,
            settings=self.settings,
            email=job.email,
            report_url=report_url,
            inspo_url=inspo_url,
        )

    def _save_cover(self, job_id: str, report_id: str, json_path: Path) -> Path | None:
        try:
            report, frame_map = load_report_json(json_path)
        except Exception:
            log.exception("could not load report for cover %s", job_id)
            return None
        frame_id = report.hook.frames[0].image if report.hook.frames else report.key_frame.image
        data_url = frame_map.get(frame_id)
        if not data_url or "," not in data_url:
            return None
        raw = base64.b64decode(data_url.split(",", 1)[1])
        covers = self.settings.data_dir / "covers"
        covers.mkdir(parents=True, exist_ok=True)
        path = covers / f"{report_id}.jpg"
        path.write_bytes(raw)
        return path
