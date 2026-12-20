from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.session import SessionLocal
from app.services import rate_limit
from app.services.summarizer import (
    LLMModelNotAllowedError,
    LLMRequestError,
    group_chunks,
    parse_json_payload,
    resolve_model,
    validate_artifact,
)
from app.services.youtube import InvalidYouTubeUrlError, chunk_snippets, extract_video_id, normalize_youtube_url


def _chunk(index: int, text: str, seconds: float = 120) -> SimpleNamespace:
    return SimpleNamespace(chunk_index=index, text=text, start_seconds=index * seconds, end_seconds=(index + 1) * seconds)


def _snippet(start: float, text: str, duration: float = 2.0) -> SimpleNamespace:
    return SimpleNamespace(start=start, duration=duration, text=text)


@pytest.mark.parametrize(
    "url",
    [
        "https://www.youtube.com/watch?v=x7X9w_GIm1s",
        "https://youtube.com/watch?v=x7X9w_GIm1s&t=42s",
        "https://youtu.be/x7X9w_GIm1s?si=abc",
        "https://www.youtube.com/embed/x7X9w_GIm1s",
        "https://www.youtube.com/shorts/x7X9w_GIm1s",
        "https://m.youtube.com/watch?v=x7X9w_GIm1s",
        "www.youtube.com/watch?v=x7X9w_GIm1s",
        "x7X9w_GIm1s",
    ],
)
def test_extract_video_id(url: str) -> None:
    assert extract_video_id(url) == "x7X9w_GIm1s"
    assert normalize_youtube_url(url) == "https://www.youtube.com/watch?v=x7X9w_GIm1s"


@pytest.mark.parametrize("url", ["https://evil.example.com/watch?v=x7X9w_GIm1s", "https://www.youtube.com/watch?v=short", "", "not a url"])
def test_extract_video_id_rejects_other_urls(url: str) -> None:
    with pytest.raises(InvalidYouTubeUrlError):
        extract_video_id(url)


def test_chunk_snippets_groups_by_time() -> None:
    snippets = [_snippet(0, "a"), _snippet(50, "b"), _snippet(130, "c"), _snippet(250, "d\nline")]
    chunks = chunk_snippets(snippets, 120)
    assert [chunk["text"] for chunk in chunks] == ["a b", "c", "d line"]
    assert [chunk["chunk_index"] for chunk in chunks] == [0, 1, 2]
    assert chunks[0]["start_seconds"] == 0 and chunks[0]["end_seconds"] == 52
    assert len(chunk_snippets(snippets, None)) == 1


def test_group_chunks_caps_calls_and_covers_every_chunk() -> None:
    chunks = [_chunk(index, f"part {index}") for index in range(180)]
    groups = group_chunks(chunks, max_groups=24)
    assert len(groups) <= 24
    joined = "\n".join(group.text for group in groups)
    assert all(f"part {index}" in joined for index in range(180))
    assert groups[0].label == "chunks 1-8" and groups[0].time_range == "00:00-16:00"
    assert groups[-1].end_seconds == 180 * 120


def test_group_chunks_keeps_one_chunk_per_call_when_short_and_skips_empty_text() -> None:
    groups = group_chunks([_chunk(1, "b"), _chunk(0, "a"), _chunk(2, "  ")], max_groups=24)
    assert [group.text for group in groups] == ["a", "b"]
    assert [group.label for group in groups] == ["chunk 1", "chunk 2"]
    with pytest.raises(LLMRequestError):
        group_chunks([_chunk(0, " ")], max_groups=24)


def test_parse_json_payload_handles_fences_and_noise() -> None:
    assert parse_json_payload('```json\n{"items": [1]}\n```') == {"items": [1]}
    assert parse_json_payload('Here you go: {"items": []} thanks') == {"items": []}
    with pytest.raises(LLMRequestError):
        parse_json_payload("no json here")


def test_validate_artifact_keeps_only_valid_items() -> None:
    payload = {"type": "flashcards", "items": [{"front": "Q", "back": "A"}, {"front": "missing back"}, "junk"]}
    result = validate_artifact("flashcards", payload)
    assert result == {
        "type": "flashcards",
        "items": [{"front": "Q", "back": "A", "source_hint": "", "source_chunk": None, "source_time": None}],
    }
    sourced = validate_artifact("outline", {"items": [{"title": "Intro", "bullets": ["x"], "source_chunk": 3, "source_time": "04:00-06:00"}]})
    assert sourced["items"][0]["source_chunk"] == 3 and sourced["items"][0]["source_time"] == "04:00-06:00"
    assert validate_artifact("key_concepts", [{"term": "t", "explanation": "e"}])["items"][0]["term"] == "t"
    with pytest.raises(LLMRequestError):
        validate_artifact("quiz", {"items": [{"question": "no choices"}]})


def test_resolve_model_allowlist() -> None:
    settings = Settings(HF_MODEL="org/model-a", HF_ALLOWED_MODELS="org/model-b, org/model-c")
    assert settings.allowed_models == ["org/model-a", "org/model-b", "org/model-c"]
    assert resolve_model(settings, None) == "org/model-a"
    assert resolve_model(settings, " org/model-c ") == "org/model-c"
    with pytest.raises(LLMModelNotAllowedError):
        resolve_model(settings, "org/model-z")


def test_rate_limit_blocks_after_limit(client: TestClient) -> None:  # client: tables exist
    db = SessionLocal()
    try:
        for _ in range(2):
            rate_limit.consume(db, bucket="test", key="k1", limit=2, window=timedelta(hours=1), message="slow down")
        with pytest.raises(HTTPException) as error:
            rate_limit.consume(db, bucket="test", key="k1", limit=2, window=timedelta(hours=1), message="slow down")
        assert error.value.status_code == 429
        rate_limit.consume(db, bucket="test", key="other", limit=2, window=timedelta(hours=1), message="slow down")
    finally:
        db.close()


def test_demo_seed_defaults_to_local_environments() -> None:
    assert Settings(ENVIRONMENT="development", SEED_DEMO_DATA=None).should_seed_demo_data is True
    assert Settings(ENVIRONMENT="production", SECRET_KEY="x" * 40, SEED_DEMO_DATA=None).should_seed_demo_data is False
    assert Settings(ENVIRONMENT="production", SECRET_KEY="x" * 40, SEED_DEMO_DATA=True).should_seed_demo_data is True
