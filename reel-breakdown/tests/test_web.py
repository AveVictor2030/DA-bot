"""API acceptance tests for the FastAPI job queue (issue #4)."""

from __future__ import annotations

import json
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from reelscan.config import Settings
from reelscan.models import FetchedPost
from reelscan.providers.base import FetchError
from reelscan.web.app import create_app
from reelscan.web.db import connect, init_db
from reelscan.web.jobs import JobStore
from tests.helpers import fake_analysis_payload


class EmptySpeech:
    def transcribe(self, audio, **kwargs):
        return iter([]), SimpleNamespace(language="en")


class FixtureSource:
    def __init__(self, path: Path):
        self.path = path

    def fetch(self, url: str) -> FetchedPost:
        return FetchedPost(
            video_path=self.path,
            source_url=url,
            account="demo_account",
            caption="fixture caption",
        )


class BoomSource:
    def fetch(self, url: str) -> FetchedPost:
        raise FetchError("private or deleted post")


@pytest.fixture
def fake_json(rubric, tmp_path) -> Path:
    path = tmp_path / "fake-analysis.json"
    path.write_text(json.dumps(fake_analysis_payload(rubric)), encoding="utf-8")
    return path


def _settings(tmp_path: Path) -> Settings:
    return Settings(_env_file=None, data_dir=tmp_path / "data", workers=1)


def _wait_status(client: TestClient, job_id: str, *, timeout: float = 60.0) -> dict:
    deadline = time.time() + timeout
    last: dict = {}
    while time.time() < deadline:
        res = client.get(f"/api/jobs/{job_id}")
        assert res.status_code == 200
        last = res.json()
        if last["status"] in {"done", "failed"}:
            return last
        time.sleep(0.2)
    raise AssertionError(f"job {job_id} did not finish: {last}")


def test_job_to_done_and_report(fixture_video, fake_json, tmp_path):
    settings = _settings(tmp_path)
    app = create_app(
        settings,
        source=FixtureSource(fixture_video),
        speech_model=EmptySpeech(),
        fake_analysis_path=fake_json,
        workers=1,
    )
    with TestClient(app) as client:
        assert client.get("/healthz").status_code == 200
        res = client.post(
            "/api/jobs",
            json={
                "url": "https://www.instagram.com/reel/AbCdEfGhIjK/",
                "email": "lead@example.com",
            },
        )
        assert res.status_code == 202
        job_id = res.json()["job_id"]
        final = _wait_status(client, job_id)
        assert final["status"] == "done"
        assert final["report_url"].startswith("/r/")
        report_id = final["report_url"].removeprefix("/r/")
        assert report_id != job_id
        html = client.get(final["report_url"])
        assert html.status_code == 200
        assert b'section class="slide"' in html.content
        store = app.state.store
        job = store.get_job(job_id)
        assert job is not None
        assert job.report_id == report_id
        inspo = store.get_inspo_by_job(job_id)
        assert inspo is not None
        assert inspo.status == "done"
        assert inspo.report_id == report_id
        assert inspo.cover_path and Path(inspo.cover_path).is_file()


def test_failed_fetch_keeps_inspo(fake_json, tmp_path):
    settings = _settings(tmp_path)
    app = create_app(
        settings,
        source=BoomSource(),
        speech_model=EmptySpeech(),
        fake_analysis_path=fake_json,
        workers=1,
    )
    with TestClient(app) as client:
        res = client.post(
            "/api/jobs",
            json={
                "url": "https://www.instagram.com/reel/FailCase12345/",
                "email": "fail@example.com",
            },
        )
        job_id = res.json()["job_id"]
        final = _wait_status(client, job_id)
        assert final["status"] == "failed"
        assert "private or deleted" in final["error"]
        inspo = app.state.store.get_inspo_by_job(job_id)
        assert inspo is not None
        assert inspo.status == "failed"


def test_invalid_url_and_email_422(fake_json, tmp_path):
    app = create_app(
        _settings(tmp_path),
        source=BoomSource(),
        speech_model=EmptySpeech(),
        fake_analysis_path=fake_json,
        workers=0,
    )
    with TestClient(app) as client:
        bad_url = client.post(
            "/api/jobs",
            json={"url": "https://example.com/not-instagram", "email": "ok@example.com"},
        )
        assert bad_url.status_code == 422
        bad_email = client.post(
            "/api/jobs",
            json={
                "url": "https://www.instagram.com/reel/AbCdEfGhIjK/",
                "email": "not-an-email",
            },
        )
        assert bad_email.status_code == 422


def test_fourth_job_rate_limited(fixture_video, fake_json, tmp_path):
    settings = _settings(tmp_path)
    app = create_app(
        settings,
        source=FixtureSource(fixture_video),
        speech_model=EmptySpeech(),
        fake_analysis_path=fake_json,
        workers=0,
    )
    payload = {
        "url": "https://www.instagram.com/reel/RateLimitReel1/",
        "email": "rate@example.com",
    }
    with TestClient(app) as client:
        for i in range(3):
            body = {
                **payload,
                "url": f"https://www.instagram.com/reel/RateLimitReel{i}/",
            }
            assert client.post("/api/jobs", json=body).status_code == 202
        fourth = client.post(
            "/api/jobs",
            json={
                **payload,
                "url": "https://www.instagram.com/reel/RateLimitReel3/",
            },
        )
        assert fourth.status_code == 429


def test_upload_job_reaches_done(fixture_video, fake_json, tmp_path):
    settings = _settings(tmp_path)
    app = create_app(
        settings,
        speech_model=EmptySpeech(),
        fake_analysis_path=fake_json,
        workers=1,
    )
    with TestClient(app) as client:
        with fixture_video.open("rb") as fh:
            res = client.post(
                "/api/jobs/upload",
                data={"email": "upload@example.com"},
                files={"file": ("clip.mp4", fh, "video/mp4")},
            )
        assert res.status_code == 202
        job_id = res.json()["job_id"]
        final = _wait_status(client, job_id)
        assert final["status"] == "done"
        report = client.get(final["report_url"])
        assert report.status_code == 200


def test_restart_requeues_running(fixture_video, fake_json, tmp_path):
    settings = _settings(tmp_path)
    db_path = settings.data_dir / "reelscan.sqlite3"
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    conn = connect(db_path)
    init_db(conn)
    store = JobStore(conn)
    job = store.create_job(
        email="restart@example.com",
        url="https://www.instagram.com/reel/RestartReel01/",
        source_kind="url",
        source_path=None,
        ip="127.0.0.1",
    )
    store.claim_job(job.id)
    claimed = store.get_job(job.id)
    assert claimed is not None and claimed.status == "running"
    conn.close()

    app = create_app(
        settings,
        source=FixtureSource(fixture_video),
        speech_model=EmptySpeech(),
        fake_analysis_path=fake_json,
        workers=1,
        db_path=db_path,
    )
    with TestClient(app) as client:
        # After lifespan bootstrap the stuck job should finish.
        final = _wait_status(client, job.id)
        assert final["status"] == "done"


def test_landing_and_status_pages(fake_json, tmp_path):
    app = create_app(
        _settings(tmp_path),
        source=BoomSource(),
        speech_model=EmptySpeech(),
        fake_analysis_path=fake_json,
        workers=0,
    )
    with TestClient(app) as client:
        home = client.get("/")
        assert home.status_code == 200
        assert b"inspiration list" in home.content.lower()
        res = client.post(
            "/api/jobs",
            json={
                "url": "https://www.instagram.com/reel/PageCheckReel1/",
                "email": "page@example.com",
            },
        )
        job_id = res.json()["job_id"]
        status = client.get(f"/s/{job_id}")
        assert status.status_code == 200
        assert b"Breaking it down" in status.content
        assert b"retry_of" in status.content
        assert b'name="email"' not in status.content


def test_upload_retry_of_keeps_original_inspo(fixture_video, fake_json, tmp_path):
    settings = _settings(tmp_path)
    app = create_app(
        settings,
        source=BoomSource(),
        speech_model=EmptySpeech(),
        fake_analysis_path=fake_json,
        workers=1,
    )
    url = "https://www.instagram.com/reel/RetryKeepInspo1/"
    with TestClient(app) as client:
        first = client.post("/api/jobs", json={"url": url, "email": "retry@example.com"})
        assert first.status_code == 202
        original_id = first.json()["job_id"]
        failed = _wait_status(client, original_id)
        assert failed["status"] == "failed"
        with fixture_video.open("rb") as fh:
            retry = client.post(
                "/api/jobs/upload",
                data={"retry_of": original_id},
                files={"file": ("clip.mp4", fh, "video/mp4")},
            )
        assert retry.status_code == 202
        new_id = retry.json()["job_id"]
        assert new_id != original_id
        done = _wait_status(client, new_id)
        assert done["status"] == "done"
        store = app.state.store
        job = store.get_job(new_id)
        assert job is not None
        assert job.url == url
        assert job.email == "retry@example.com"
        inspo = store.get_inspo("retry@example.com", url)
        assert inspo is not None
        assert inspo.job_id == new_id
        assert inspo.status == "done"
        assert inspo.report_id is not None
        # Still only one inspo row for this email+url.
        with store._lock:
            n = store._conn.execute(
                "SELECT COUNT(*) AS n FROM inspo WHERE email = ? AND url = ?",
                ("retry@example.com", url),
            ).fetchone()["n"]
        assert int(n) == 1


def test_upload_retry_skips_rate_limit(fixture_video, fake_json, tmp_path):
    settings = _settings(tmp_path)
    app = create_app(
        settings,
        source=BoomSource(),
        speech_model=EmptySpeech(),
        fake_analysis_path=fake_json,
        workers=0,
    )
    email = "retry-rate@example.com"
    with TestClient(app) as client:
        ids = []
        for i in range(3):
            res = client.post(
                "/api/jobs",
                json={
                    "url": f"https://www.instagram.com/reel/RetryRate{i}xxxx/",
                    "email": email,
                },
            )
            assert res.status_code == 202
            ids.append(res.json()["job_id"])
        blocked = client.post(
            "/api/jobs",
            json={"url": "https://www.instagram.com/reel/RetryRateBlocked/", "email": email},
        )
        assert blocked.status_code == 429
        with fixture_video.open("rb") as fh:
            retry = client.post(
                "/api/jobs/upload",
                data={"retry_of": ids[0]},
                files={"file": ("clip.mp4", fh, "video/mp4")},
            )
        assert retry.status_code == 202


def test_trust_proxy_off_ignores_forwarded_for(fake_json, tmp_path):
    settings = Settings(_env_file=None, data_dir=tmp_path / "data", workers=0, trust_proxy=False)
    app = create_app(
        settings,
        source=BoomSource(),
        speech_model=EmptySpeech(),
        fake_analysis_path=fake_json,
        workers=0,
    )
    with TestClient(app) as client:
        for i in range(3):
            res = client.post(
                "/api/jobs",
                json={
                    "url": f"https://www.instagram.com/reel/ProxyOff{i}aaaa/",
                    "email": f"proxyoff{i}@example.com",
                },
                headers={"X-Forwarded-For": "203.0.113.9"},
            )
            assert res.status_code == 202
        # Without TRUST_PROXY, all share the TestClient host, so the 4th IP bucket fills.
        fourth = client.post(
            "/api/jobs",
            json={
                "url": "https://www.instagram.com/reel/ProxyOff3aaaa/",
                "email": "proxyoff3@example.com",
            },
            headers={"X-Forwarded-For": "203.0.113.9"},
        )
        assert fourth.status_code == 429


def test_missing_source_user_facing_error(fake_json, tmp_path):
    app = create_app(
        _settings(tmp_path),
        source=None,
        speech_model=EmptySpeech(),
        fake_analysis_path=fake_json,
        workers=1,
    )
    with TestClient(app) as client:
        res = client.post(
            "/api/jobs",
            json={
                "url": "https://www.instagram.com/reel/NoSourceReel01/",
                "email": "nosource@example.com",
            },
        )
        final = _wait_status(client, res.json()["job_id"])
        assert final["status"] == "failed"
        assert final["error"] == "We could not download this video. Upload the file instead."


def test_admin_batch_job_skips_limit_email_and_lists(fixture_video, fake_json, tmp_path):
    settings = Settings(
        _env_file=None, data_dir=tmp_path / "data", workers=1, admin_token="s3cret"
    )

    class Mailer:
        def __init__(self):
            self.sent = []

        def send(self, **kwargs):
            self.sent.append(kwargs)

    mailer = Mailer()
    app = create_app(
        settings,
        source=FixtureSource(fixture_video),
        speech_model=EmptySpeech(),
        fake_analysis_path=fake_json,
        workers=1,
        email_client=mailer,
    )
    url = "https://www.instagram.com/reel/AbCdEfGhIjK/"
    with TestClient(app) as client:
        assert client.post("/api/admin/jobs", json={"url": url}).status_code == 401
        bad = {"X-Admin-Token": "nope"}
        assert client.post("/api/admin/jobs", json={"url": url}, headers=bad).status_code == 401
        auth = {"X-Admin-Token": "s3cret"}
        ids = []
        for _ in range(4):
            res = client.post("/api/admin/jobs", json={"url": url}, headers=auth)
            assert res.status_code == 202
            ids.append(res.json()["job_id"])
        final = _wait_status(client, ids[0])
        assert final["status"] == "done"
        for job_id in ids[1:]:
            assert _wait_status(client, job_id)["status"] == "done"
        report_id = final["report_url"].removeprefix("/r/")
        assert client.get(f"/api/admin/reports/{report_id}.json").status_code == 401
        res = client.get(f"/api/admin/reports/{report_id}.json", headers=auth)
        assert res.status_code == 200
        assert "rubric_version" in res.json()
        missing = client.get("/api/admin/reports/nothere.json", headers=auth)
        assert missing.status_code == 404
        store = app.state.store
        assert store.get_inspo_by_job(ids[0]) is None
        assert store.list_all_inspo() == []
    assert mailer.sent == []


def test_admin_job_403_when_not_configured(fake_json, tmp_path):
    app = create_app(
        _settings(tmp_path),
        source=BoomSource(),
        speech_model=EmptySpeech(),
        fake_analysis_path=fake_json,
        workers=0,
    )
    with TestClient(app) as client:
        res = client.post(
            "/api/admin/jobs",
            json={"url": "https://www.instagram.com/reel/AbCdEfGhIjK/"},
            headers={"X-Admin-Token": "x"},
        )
        assert res.status_code == 403
