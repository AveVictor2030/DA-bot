"""Instagram fetch via Apify actors (SPEC § 5)."""

from __future__ import annotations

import logging
import re
import secrets
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from reelscan.config import Settings
from reelscan.models import FetchedPost
from reelscan.providers.base import FetchError

log = logging.getLogger(__name__)

DEFAULT_POST_ACTOR = "apify/instagram-scraper"
DEFAULT_PROFILE_ACTOR = "apify/instagram-scraper"

_SHORTCODE = re.compile(
    r"^https?://(?:www\.)?instagram\.com/(?P<kind>reel|reels|p|tv)/(?P<code>[A-Za-z0-9_-]+)/?",
    re.IGNORECASE,
)

HttpGet = Callable[[str, Path], None]


def normalize_instagram_url(url: str) -> str:
    """Canonical public post URL: https://www.instagram.com/{reel|p|tv}/{code}/"""
    raw = (url or "").strip()
    if not raw:
        raise FetchError("missing Instagram URL")
    parsed = urlparse(raw)
    if parsed.scheme not in {"http", "https"}:
        raise FetchError("Instagram URL must start with https://")
    host = (parsed.netloc or "").lower()
    if host.startswith("www."):
        host = host[4:]
    if host != "instagram.com":
        raise FetchError("URL must be an Instagram link")
    path = parsed.path or ""
    match = _SHORTCODE.match(f"https://www.instagram.com{path}")
    if not match:
        raise FetchError("URL must be a public Instagram /reel/, /reels/, /p/ or /tv/ link")
    kind = match.group("kind").lower()
    if kind == "reels":
        kind = "reel"
    code = match.group("code")
    return f"https://www.instagram.com/{kind}/{code}/"


def map_post_item(item: dict[str, Any]) -> dict[str, Any]:
    """Isolate actor field names so swapping actors is a small change."""
    video_url = item.get("videoUrl") or item.get("video_url")
    product = (item.get("productType") or item.get("type") or "").lower()
    is_video = bool(video_url) or product in {"clips", "reel", "reels", "video"}
    views = item.get("videoViewCount")
    if views is None:
        views = item.get("videoPlayCount")
    account = item.get("ownerUsername") or item.get("owner_username")
    if not account:
        owner = item.get("owner")
        if isinstance(owner, dict):
            account = owner.get("username")
    caption = item.get("caption")
    if isinstance(caption, dict):
        caption = caption.get("text")
    posted_at = None
    ts = item.get("timestamp") or item.get("takenAt") or item.get("taken_at")
    if isinstance(ts, str) and ts:
        try:
            posted_at = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        except ValueError:
            posted_at = None
    elif isinstance(ts, (int, float)):
        posted_at = datetime.fromtimestamp(ts)
    likes = item.get("likesCount")
    if likes is not None and int(likes) < 0:
        likes = None
    comments = item.get("commentsCount")
    if comments is not None and int(comments) < 0:
        comments = None
    return {
        "video_url": video_url if isinstance(video_url, str) and video_url else None,
        "is_video": is_video,
        "account": account if isinstance(account, str) and account else None,
        "caption": caption if isinstance(caption, str) else None,
        "posted_at": posted_at,
        "views": int(views) if isinstance(views, (int, float)) else None,
        "likes": int(likes) if isinstance(likes, (int, float)) else None,
        "comments": int(comments) if isinstance(comments, (int, float)) else None,
        "error": item.get("error") or item.get("errorDescription"),
    }


def map_profile_views(items: list[dict[str, Any]], *, limit: int = 12) -> list[int]:
    """Best-effort recent video view counts from a profile actor run."""
    views: list[int] = []
    for item in items:
        mapped = map_post_item(item)
        if not mapped["is_video"]:
            continue
        if mapped["views"] is None:
            continue
        views.append(int(mapped["views"]))
        if len(views) >= limit:
            break
    return views


def _default_download(url: str, dest: Path) -> None:
    import urllib.error
    import urllib.request

    try:
        with urllib.request.urlopen(url, timeout=120) as resp:  # noqa: S310 — CDN URL from Apify
            dest.write_bytes(resp.read())
    except urllib.error.URLError as exc:
        raise FetchError("We could not download this video. Upload the file instead.") from exc


class ApifyInstagram:
    """Fetch a public Instagram post through configured Apify actors."""

    def __init__(
        self,
        settings: Settings,
        *,
        client=None,
        download: HttpGet | None = None,
        download_dir: Path | None = None,
    ):
        self.settings = settings
        self._client = client
        self._download = download or _default_download
        self.download_dir = download_dir or (settings.data_dir / "downloads")
        self.download_dir.mkdir(parents=True, exist_ok=True)

    @property
    def post_actor(self) -> str:
        return self.settings.apify_post_actor or DEFAULT_POST_ACTOR

    @property
    def profile_actor(self) -> str:
        return self.settings.apify_profile_actor or DEFAULT_PROFILE_ACTOR

    def _apify(self):
        if self._client is not None:
            return self._client
        token = self.settings.apify_token
        if not token:
            raise FetchError("We could not download this video. Upload the file instead.")
        try:
            from apify_client import ApifyClient
        except ImportError as exc:
            raise FetchError("We could not download this video. Upload the file instead.") from exc
        return ApifyClient(token)

    def _dataset_id(self, run: Any) -> str | None:
        if run is None:
            return None
        if isinstance(run, dict):
            return run.get("defaultDatasetId") or run.get("default_dataset_id")
        return getattr(run, "default_dataset_id", None) or getattr(run, "defaultDatasetId", None)

    def _run_status(self, run: Any) -> str | None:
        if run is None:
            return None
        if isinstance(run, dict):
            value = run.get("status")
        else:
            value = getattr(run, "status", None)
        if value is None:
            return None
        return str(getattr(value, "value", value)).upper()

    def _run_actor(
        self, actor_id: str, run_input: dict[str, Any], *, timeout_s: float
    ) -> list[dict[str, Any]]:
        client = self._apify()
        try:
            run = client.actor(actor_id).call(
                run_input=run_input,
                timeout=timedelta(seconds=timeout_s),
            )
        except FetchError:
            raise
        except Exception as exc:
            log.exception("apify actor %s failed", actor_id)
            message = str(exc).lower()
            if (
                isinstance(exc, TimeoutError)
                or "timed out" in message
                or "timeout awaiting" in message
            ):
                raise FetchError(
                    "Downloading this video timed out. Upload the file instead."
                ) from exc
            raise FetchError("We could not download this video. Upload the file instead.") from exc
        dataset_id = self._dataset_id(run)
        status = self._run_status(run)
        if status and status not in {"SUCCEEDED", "READY"} and not dataset_id:
            raise FetchError("We could not download this video. Upload the file instead.")
        if not dataset_id:
            raise FetchError("We could not download this video. Upload the file instead.")
        raw_items = list(client.dataset(dataset_id).iterate_items())
        items: list[dict[str, Any]] = []
        for item in raw_items:
            if isinstance(item, dict):
                items.append(item)
            elif hasattr(item, "model_dump"):
                dumped = item.model_dump(by_alias=True)
                if isinstance(dumped, dict):
                    items.append(dumped)
        return items

    def fetch(self, url: str) -> FetchedPost:
        canonical = normalize_instagram_url(url)
        if not self.settings.apify_token and self._client is None:
            raise FetchError("We could not download this video. Upload the file instead.")

        items = self._run_actor(
            self.post_actor,
            {
                "directUrls": [canonical],
                "resultsType": "posts",
                "resultsLimit": 1,
            },
            timeout_s=120,
        )
        if not items:
            raise FetchError(
                "This post looks private, deleted, or unavailable. Upload the file instead."
            )
        mapped = map_post_item(items[0])
        if mapped.get("error"):
            raise FetchError(
                "This post looks private, deleted, or unavailable. Upload the file instead."
            )
        if not mapped["video_url"]:
            raise FetchError(
                "This Instagram post has no downloadable video "
                "(image-only posts are not supported). Upload an mp4 instead."
            )

        dest = self.download_dir / f"{secrets.token_urlsafe(12)}.mp4"
        try:
            self._download(mapped["video_url"], dest)
        except FetchError:
            dest.unlink(missing_ok=True)
            raise
        if not dest.is_file() or dest.stat().st_size == 0:
            dest.unlink(missing_ok=True)
            raise FetchError("We could not download this video. Upload the file instead.")

        recent: list[int] = []
        account = mapped["account"]
        if account:
            try:
                profile_items = self._run_actor(
                    self.profile_actor,
                    {
                        "directUrls": [f"https://www.instagram.com/{account}/"],
                        "resultsType": "posts",
                        "resultsLimit": 12,
                    },
                    timeout_s=60,
                )
                recent = map_profile_views(profile_items, limit=12)
            except Exception:
                log.exception("apify profile baseline failed for %s", account)
                recent = []

        return FetchedPost(
            video_path=dest,
            source_url=canonical,
            account=account,
            caption=mapped["caption"],
            posted_at=mapped["posted_at"],
            views=mapped["views"],
            likes=mapped["likes"],
            comments=mapped["comments"],
            account_recent_views=recent,
        )
