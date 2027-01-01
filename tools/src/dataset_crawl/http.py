"""Polite HTTP transport and client for public web crawling."""

from __future__ import annotations

import gzip
import http.cookiejar
import os
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from dataset_core.paths import DatasetPrepError

_RETRYABLE_STATUS = frozenset({429, 500, 502, 503, 504})


class CrawlHttpError(DatasetPrepError):
    """HTTP/network failure while discovering or downloading crawl media."""

    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class HttpResponse:
    url: str
    status: int
    headers: Mapping[str, str]
    body: bytes


@dataclass(frozen=True)
class MediaDownload:
    body: bytes
    content_type: str
    url: str


class HttpTransport(Protocol):
    def fetch(
        self,
        url: str,
        *,
        headers: Mapping[str, str],
        timeout: float,
        max_bytes: int,
        method: str = "GET",
        body: bytes | None = None,
    ) -> HttpResponse:
        """Perform one HTTP request and return status, headers, and bounded body."""
        ...


def _lower_headers(headers: Any) -> dict[str, str]:
    if headers is None:
        return {}
    try:
        return {str(key).lower(): str(value) for key, value in headers.items()}
    except AttributeError:
        return {}


def _snippet(body: bytes, limit: int = 200) -> str:
    text = " ".join(body.decode("utf-8", errors="replace").split())
    return text[:limit]


def _build_url(url: str, params: Mapping[str, str] | None) -> str:
    if not params:
        return url
    parts = urlsplit(url)
    query_items = parse_qsl(parts.query, keep_blank_values=True)
    query_items.extend(params.items())
    return urlunsplit(
        (
            parts.scheme,
            parts.netloc,
            parts.path,
            urlencode(query_items),
            parts.fragment,
        )
    )


def _parse_retry_after(raw: str | None) -> float | None:
    if raw is None:
        return None
    try:
        value = float(raw.strip())
    except ValueError:
        return None
    return value if value >= 0 else None


class UrllibTransport:
    """Default stdlib urllib transport with cookie jar and bounded body reads."""

    def __init__(self) -> None:
        self._cookie_jar = http.cookiejar.CookieJar()
        self._opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self._cookie_jar)
        )

    def fetch(
        self,
        url: str,
        *,
        headers: Mapping[str, str],
        timeout: float,
        max_bytes: int,
        method: str = "GET",
        body: bytes | None = None,
    ) -> HttpResponse:
        request = urllib.request.Request(
            url, data=body, headers=dict(headers), method=method
        )
        try:
            with self._opener.open(request, timeout=timeout) as response:
                status = int(response.getcode() or 200)
                response_headers = _lower_headers(response.headers)
                response_body = response.read(max_bytes + 1)
                final_url = str(response.geturl() or url)
        except urllib.error.HTTPError as exc:
            status = int(exc.code)
            response_headers = _lower_headers(exc.headers)
            response_body = exc.read(min(max_bytes + 1, 1024 * 1024))
            final_url = str(getattr(exc, "url", None) or url)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise CrawlHttpError(f"Request failed for {url}: {exc}") from exc

        if len(response_body) > max_bytes:
            raise CrawlHttpError(
                f"Response exceeds max_download_bytes ({max_bytes}) for {final_url}"
            )
        encoding = response_headers.get("content-encoding", "").strip().lower()
        if encoding == "gzip":
            try:
                response_body = gzip.decompress(response_body)
            except OSError as exc:
                raise CrawlHttpError(
                    f"Failed to decompress gzip response from {final_url}: {exc}"
                ) from exc
            if len(response_body) > max_bytes:
                raise CrawlHttpError(
                    f"Response exceeds max_download_bytes ({max_bytes}) for {final_url}"
                )
        return HttpResponse(
            url=final_url,
            status=status,
            headers=response_headers,
            body=response_body,
        )


class CrawlHttpClient:
    """Rate-limited, retrying client used by crawl providers."""

    def __init__(
        self,
        *,
        transport: HttpTransport | None = None,
        user_agent: str,
        timeout: float = 30.0,
        request_delay_seconds: float = 1.0,
        max_download_bytes: int = 200 * 1024 * 1024,
        max_retries: int = 2,
        max_retry_delay: float = 10.0,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.transport: HttpTransport = transport or UrllibTransport()
        self.user_agent = user_agent
        self.timeout = timeout
        self.request_delay_seconds = request_delay_seconds
        self.max_download_bytes = max_download_bytes
        self.max_retries = max_retries
        self.max_retry_delay = max_retry_delay
        self._sleep = sleep
        self._clock = clock
        self._last_request_by_host: dict[str, float] = {}

    def _throttle(self, host: str) -> None:
        if self.request_delay_seconds <= 0 or not host:
            return
        now = self._clock()
        last = self._last_request_by_host.get(host)
        if last is not None:
            wait = self.request_delay_seconds - (now - last)
            if wait > 0:
                self._sleep(wait)
        self._last_request_by_host[host] = self._clock()

    def request(
        self,
        url: str,
        *,
        params: Mapping[str, str] | None = None,
        headers: Mapping[str, str] | None = None,
        method: str = "GET",
        body: bytes | None = None,
    ) -> HttpResponse:
        full_url = _build_url(url, params)
        host = urlsplit(full_url).netloc.lower()
        request_headers = {"User-Agent": self.user_agent, "Accept": "*/*"}
        if headers:
            request_headers.update(headers)

        attempt = 0
        while True:
            self._throttle(host)
            response = self.transport.fetch(
                full_url,
                headers=request_headers,
                timeout=self.timeout,
                max_bytes=self.max_download_bytes,
                method=method,
                body=body,
            )
            if response.status in _RETRYABLE_STATUS and attempt < self.max_retries:
                retry_after = _parse_retry_after(response.headers.get("retry-after"))
                delay = (
                    retry_after
                    if retry_after is not None
                    else min(2.0**attempt, self.max_retry_delay)
                )
                self._sleep(max(0.0, min(delay, self.max_retry_delay)))
                attempt += 1
                continue
            if response.status >= 400:
                raise CrawlHttpError(
                    f"HTTP {response.status} for {full_url}: {_snippet(response.body)}",
                    status=response.status,
                )
            return response
        raise AssertionError("unreachable")

    def get_json(
        self,
        url: str,
        *,
        params: Mapping[str, str] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> object:
        request_headers = {"Accept": "application/json, text/javascript, */*; q=0.01"}
        if headers:
            request_headers.update(headers)
        response = self.request(url, params=params, headers=request_headers)
        try:
            return _json_loads(response.body)
        except (UnicodeDecodeError, ValueError) as exc:
            raise CrawlHttpError(
                f"Expected JSON from {response.url} but got: {_snippet(response.body)}",
                status=response.status,
            ) from exc

    def get_text(
        self,
        url: str,
        *,
        params: Mapping[str, str] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> str:
        request_headers = {
            "Accept": (
                "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
            )
        }
        if headers:
            request_headers.update(headers)
        response = self.request(url, params=params, headers=request_headers)
        return response.body.decode("utf-8", errors="replace")

    def post_form(
        self,
        url: str,
        *,
        form: Mapping[str, str],
        headers: Mapping[str, str] | None = None,
    ) -> str:
        request_headers = {
            "Accept": (
                "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
            ),
            "Content-Type": "application/x-www-form-urlencoded",
        }
        if headers:
            request_headers.update(headers)
        response = self.request(
            url,
            headers=request_headers,
            method="POST",
            body=urlencode(form).encode("utf-8"),
        )
        return response.body.decode("utf-8", errors="replace")

    def get_bytes(
        self,
        url: str,
        *,
        headers: Mapping[str, str] | None = None,
    ) -> MediaDownload:
        response = self.request(url, headers=headers)
        content_type = (
            response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        )
        head = response.body.lstrip()[:32].lower()
        if (
            content_type.startswith("text/")
            or "html" in content_type
            or head.startswith((b"<!doctype", b"<html"))
        ):
            raise CrawlHttpError(
                f"Expected media but got HTML/text from {response.url}",
                status=response.status,
            )
        return MediaDownload(
            body=response.body, content_type=content_type, url=response.url
        )


def _json_loads(body: bytes) -> object:
    import json

    return json.loads(body.decode("utf-8"))


def download_hls_with_ffmpeg(
    url: str,
    output_path: Path,
    *,
    headers: Mapping[str, str] | None = None,
    timeout_seconds: float = 600.0,
) -> None:
    """Fetch an HLS playlist into a local media file using ffmpeg."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise DatasetPrepError(
            "HLS video download requires ffmpeg on PATH (also needed by extract-video)."
        )
    command = [
        ffmpeg,
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
    ]
    if headers:
        header_blob = "".join(f"{key}: {value}\r\n" for key, value in headers.items())
        command.extend(["-headers", header_blob])
    command.extend(
        [
            "-i",
            url,
            "-c",
            "copy",
            "-movflags",
            "+faststart",
            str(output_path),
        ]
    )
    proc = subprocess.run(
        command,
        capture_output=True,
        text=True,
        check=False,
        timeout=timeout_seconds,
    )
    if proc.returncode != 0 or not output_path.is_file():
        raise DatasetPrepError(
            f"HLS download failed for {url}: {proc.stderr.strip() or proc.returncode}"
        )
    os.chmod(output_path, 0o644)
