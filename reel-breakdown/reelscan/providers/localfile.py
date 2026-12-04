from pathlib import Path

from reelscan.models import FetchedPost
from reelscan.providers.base import FetchError


class LocalFile:
    """A video already on disk. Public metrics are unknown, so they stay None."""

    def fetch(self, url: str) -> FetchedPost:
        path = Path(url).expanduser()
        if not path.is_file():
            raise FetchError(f"no video file at {path}")
        return FetchedPost(video_path=path, source_url=str(path))
