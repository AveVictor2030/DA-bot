"""Email, inspo and admin surfaces for issue #6."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from reelscan.config import Settings
from reelscan.web.app import create_app
from reelscan.web.emailer import send_report_email
from tests.helpers import fake_analysis_payload
from tests.test_web import (
    BoomSource,
    EmptySpeech,
    FixtureSource,
    _settings,
    _wait_status,
)


@pytest.fixture
def fake_json(rubric, tmp_path) -> Path:
    path = tmp_path / "fake-analysis.json"
    path.write_text(json.dumps(fake_analysis_payload(rubric)), encoding="utf-8")
    return path


class RecordingMailer:
    def __init__(self):
        self.sent = []

    def send(self, *, to: str, subject: str, html: str) -> None:
        self.sent.append({"to": to, "subject": subject, "html": html})


def test_email_skipped_without_client():
    send_report_email(
        None,
        settings=Settings(_env_file=None),
        email="a@example.com",
        report_url="https://example.com/r/x",
        inspo_url="https://example.com/inspo/y",
    )


def test_email_sent_with_fake_client(fixture_video, fake_json, tmp_path):
    mailer = RecordingMailer()
    settings = Settings(
        _env_file=None,
        data_dir=tmp_path / "data",
        workers=1,
        public_base_url="https://app.example",
        admin_token="secret",
    )
    app = create_app(
        settings,
        source=FixtureSource(fixture_video),
        speech_model=EmptySpeech(),
        fake_analysis_path=fake_json,
        workers=1,
        email_client=mailer,
    )
    with TestClient(app) as client:
        res = client.post(
            "/api/jobs",
            json={
                "url": "https://www.instagram.com/reel/EmailCheckReel1/",
                "email": "mail@example.com",
            },
        )
        job_id = res.json()["job_id"]
        final = _wait_status(client, job_id)
        assert final["status"] == "done"
    assert len(mailer.sent) == 1
    assert mailer.sent[0]["to"] == "mail@example.com"
    assert "https://app.example/r/" in mailer.sent[0]["html"]
    assert "/inspo/" in mailer.sent[0]["html"]


def test_admin_requires_token(fake_json, tmp_path):
    settings = _settings(tmp_path).model_copy(update={"admin_token": "secret"})
    app = create_app(
        settings,
        speech_model=EmptySpeech(),
        fake_analysis_path=fake_json,
        workers=0,
    )
    with TestClient(app) as client:
        assert client.get("/admin/inspo").status_code == 401
        assert client.get("/admin/inspo.csv").status_code == 401
        assert client.get("/admin/inspo?token=wrong").status_code == 401
        ok = client.get("/admin/inspo?token=secret")
        assert ok.status_code == 200
        csv_res = client.get("/admin/inspo.csv?token=secret")
        assert csv_res.status_code == 200
        assert "email,url" in csv_res.text


def test_inspo_page_shows_failed(fake_json, tmp_path):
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
                "url": "https://www.instagram.com/reel/InspoFailReel01/",
                "email": "inspo@example.com",
            },
        )
        job_id = res.json()["job_id"]
        assert _wait_status(client, job_id)["status"] == "failed"
        token = app.state.store.get_list_token("inspo@example.com")
        page = client.get(f"/inspo/{token}")
        assert page.status_code == 200
        assert b"Analysis failed" in page.content
