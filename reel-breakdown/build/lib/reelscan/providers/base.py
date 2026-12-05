from typing import Protocol, runtime_checkable

from reelscan.models import FetchedPost


class FetchError(Exception):
    """The source returned no usable video (private, deleted, image post, missing file)."""


@runtime_checkable
class VideoSource(Protocol):
    def fetch(self, url: str) -> FetchedPost: ...
