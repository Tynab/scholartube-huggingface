from __future__ import annotations

import logging
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any, Protocol
from urllib.parse import parse_qs, urlparse

logger = logging.getLogger(__name__)

YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtube-nocookie.com", "www.youtube-nocookie.com"}
SHORT_HOSTS = {"youtu.be", "www.youtu.be"}
VIDEO_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{11}$")
PATH_PREFIXES = ("/embed/", "/shorts/", "/live/", "/v/")
DEFAULT_LANGUAGES = ("vi", "en")
OEMBED_URL = "https://www.youtube.com/oembed"


class InvalidYouTubeUrlError(ValueError):
    """The URL is not a YouTube video URL."""


class TranscriptUnavailableError(RuntimeError):
    """The transcript could not be fetched; the message is safe to show to users."""


class _Snippet(Protocol):
    text: str
    start: float
    duration: float


@dataclass(slots=True)
class LoadedTranscript:
    source_url: str
    title: str | None
    channel: str | None
    duration_seconds: int | None
    language: str | None
    chunks: list[dict[str, Any]]


def extract_video_id(url: str) -> str:
    cleaned = re.sub(r"\s+", "", url or "")
    if VIDEO_ID_PATTERN.match(cleaned):
        return cleaned
    parsed = urlparse(cleaned if "://" in cleaned else f"https://{cleaned}")
    host = (parsed.hostname or "").lower()

    candidate = ""
    if host in SHORT_HOSTS:
        candidate = parsed.path.lstrip("/").split("/")[0]
    elif host in YOUTUBE_HOSTS:
        if parsed.path == "/watch":
            candidate = parse_qs(parsed.query).get("v", [""])[0]
        else:
            for prefix in PATH_PREFIXES:
                if parsed.path.startswith(prefix):
                    candidate = parsed.path[len(prefix) :].split("/")[0]
                    break

    if not VIDEO_ID_PATTERN.match(candidate):
        raise InvalidYouTubeUrlError("Provide a valid YouTube video URL.")
    return candidate


def normalize_youtube_url(url: str) -> str:
    """Canonical watch URL, so the same video is stored once whatever link form was used."""
    return f"https://www.youtube.com/watch?v={extract_video_id(url)}"


def load_transcript(
    youtube_url: str,
    *,
    add_video_info: bool,
    chunked: bool,
    chunk_size_seconds: int,
    preferred_languages: Sequence[str] | None = None,
    translate_to: str | None = None,
    proxy_url: str | None = None,
    timeout_seconds: float = 20,
) -> LoadedTranscript:
    """Fetch a transcript, trying `preferred_languages` in order, then any available track.

    With `translate_to`, a track in another language is translated by YouTube to that language.
    """
    video_id = extract_video_id(youtube_url)
    canonical_url = f"https://www.youtube.com/watch?v={video_id}"
    languages = list(preferred_languages or DEFAULT_LANGUAGES)
    snippets, language = _fetch_snippets(
        video_id, languages=languages, translate_to=translate_to, proxy_url=proxy_url, timeout_seconds=timeout_seconds
    )
    if not snippets:
        raise TranscriptUnavailableError("This video has an empty transcript.")

    chunks = chunk_snippets(snippets, chunk_size_seconds if chunked else None, language=language)
    last = snippets[-1]
    title, channel = _fetch_video_info(canonical_url) if add_video_info else (None, None)
    return LoadedTranscript(
        source_url=canonical_url,
        title=title,
        channel=channel,
        duration_seconds=int(last.start + last.duration),
        language=language,
        chunks=chunks,
    )


def chunk_snippets(snippets: Sequence[_Snippet], chunk_size_seconds: int | None, *, language: str | None = None) -> list[dict[str, Any]]:
    """Group transcript snippets into chunks of about `chunk_size_seconds` (one chunk when None)."""
    groups: list[list[_Snippet]] = []
    current: list[_Snippet] = []
    window_start = snippets[0].start if snippets else 0.0
    for snippet in snippets:
        if current and chunk_size_seconds and snippet.start - window_start >= chunk_size_seconds:
            groups.append(current)
            current = []
            window_start = snippet.start
        current.append(snippet)
    if current:
        groups.append(current)

    chunks: list[dict[str, Any]] = []
    for index, group in enumerate(groups):
        text = " ".join(_clean_text(item.text) for item in group).strip()
        if not text:
            continue
        chunks.append(
            {
                "chunk_index": len(chunks),
                "start_seconds": float(group[0].start),
                "end_seconds": float(group[-1].start + group[-1].duration),
                "text": text,
                "extra_metadata": {"language": language, "source_group": index},
            }
        )
    return chunks


def _fetch_snippets(
    video_id: str,
    *,
    languages: list[str],
    translate_to: str | None,
    proxy_url: str | None,
    timeout_seconds: float = 20,
) -> tuple[list[_Snippet], str | None]:
    from youtube_transcript_api import (
        CouldNotRetrieveTranscript,
        NoTranscriptFound,
        NotTranslatable,
        RequestBlocked,
        TranscriptsDisabled,
        TranslationLanguageNotAvailable,
        VideoUnavailable,
        YouTubeTranscriptApi,
    )
    from youtube_transcript_api.proxies import GenericProxyConfig

    proxy_config = GenericProxyConfig(http_url=proxy_url, https_url=proxy_url) if proxy_url else None
    api = YouTubeTranscriptApi(proxy_config=proxy_config, http_client=_session_with_timeout(timeout_seconds))
    try:
        transcript_list = api.list(video_id)
        try:
            transcript = transcript_list.find_transcript(languages)
        except NoTranscriptFound:
            transcript = next(iter(transcript_list), None)
            if transcript is None:
                raise TranscriptUnavailableError("This video has no transcript.") from None
        language = getattr(transcript, "language_code", None)
        if translate_to and language != translate_to:
            try:
                transcript = transcript.translate(translate_to)
            except (NotTranslatable, TranslationLanguageNotAvailable) as exc:
                raise TranscriptUnavailableError(f"The subtitles of this video cannot be translated to {translate_to!r}.") from exc
            language = translate_to
        fetched = transcript.fetch()
        return list(_iter_snippets(fetched)), language
    except TranscriptUnavailableError:
        raise
    except TranscriptsDisabled as exc:
        raise TranscriptUnavailableError("Transcripts are disabled for this video.") from exc
    except VideoUnavailable as exc:
        raise TranscriptUnavailableError("This video is unavailable.") from exc
    except RequestBlocked as exc:
        logger.warning("YouTube blocked a transcript request for %s", video_id)
        raise TranscriptUnavailableError(
            "YouTube blocked transcript requests from this server. Configure YOUTUBE_PROXY_URL and try again."
        ) from exc
    except CouldNotRetrieveTranscript as exc:
        logger.warning("Could not retrieve transcript for %s: %s", video_id, exc.__class__.__name__)
        raise TranscriptUnavailableError("The transcript for this video could not be retrieved.") from exc
    except Exception as exc:
        logger.exception("Unexpected error while fetching transcript for %s", video_id)
        raise TranscriptUnavailableError("The transcript for this video could not be retrieved.") from exc


def _session_with_timeout(timeout_seconds: float):
    """A requests session whose calls time out (requests has no default timeout)."""
    import requests

    class _TimeoutSession(requests.Session):
        def request(self, *args: Any, **kwargs: Any) -> requests.Response:
            kwargs.setdefault("timeout", timeout_seconds)
            return super().request(*args, **kwargs)

    return _TimeoutSession()


def _iter_snippets(fetched: Iterable[_Snippet]) -> Iterable[_Snippet]:
    for snippet in fetched:
        if getattr(snippet, "text", None) is not None:
            yield snippet


def _fetch_video_info(canonical_url: str) -> tuple[str | None, str | None]:
    import httpx

    try:
        response = httpx.get(OEMBED_URL, params={"url": canonical_url, "format": "json"}, timeout=10)
        response.raise_for_status()
        data = response.json()
    except (httpx.HTTPError, ValueError):
        logger.info("Could not load video info for %s", canonical_url)
        return None, None
    return data.get("title"), data.get("author_name")


def _clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("\n", " ")).strip()
