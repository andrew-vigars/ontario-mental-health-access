"""Streaming, retrying downloads adapted from GeoCANOE acquisition/_download.py.

The local version intentionally restarts partial transfers rather than appending
unverified HTTP ranges, and never overwrites a completed destination.
"""
from __future__ import annotations

import time
from pathlib import Path
from collections.abc import Callable

import requests


def download_file(url: str, destination: Path, *, timeout: float = 120,
                  max_retries: int = 3, retry_delay: float = 5,
                  chunk_size: int = 1024 * 1024,
                  request_get: Callable | None = None,
                  sleep: Callable[[float], None] = time.sleep) -> Path:
    """Stream a response to a part file and publish only after completion."""
    if max_retries < 1 or chunk_size < 1:
        raise ValueError("Retry count and chunk size must be positive")
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        raise FileExistsError(destination)
    partial = destination.with_suffix(destination.suffix + ".part")
    get = request_get or requests.get
    headers = {"User-Agent": "Ontario-Mental-Health-Access/0.1 (public-data research)",
               "Accept-Encoding": "identity"}
    last_error = None
    for attempt in range(max_retries):
        try:
            with get(url, headers=headers, stream=True, timeout=timeout) as response:
                response.raise_for_status()
                if response.status_code != 200:
                    raise OSError(f"Unexpected HTTP status {response.status_code}")
                size_header = response.headers.get("Content-Length")
                encoding = response.headers.get("Content-Encoding", "identity").lower()
                expected = int(size_header) if size_header and size_header.isdigit() and encoding == "identity" else None
                with partial.open("wb") as stream:
                    for chunk in response.iter_content(chunk_size=chunk_size):
                        if chunk:
                            stream.write(chunk)
                actual = partial.stat().st_size
                if actual == 0 or (expected is not None and actual != expected):
                    raise OSError(f"Incomplete transfer: {actual} bytes; expected {expected}")
            if destination.exists():
                raise FileExistsError(destination)
            partial.rename(destination)
            return destination
        except (requests.RequestException, OSError) as exc:
            last_error = exc
            partial.unlink(missing_ok=True)
            if attempt + 1 < max_retries:
                sleep(retry_delay)
    raise RuntimeError(f"Failed to acquire {url}") from last_error
