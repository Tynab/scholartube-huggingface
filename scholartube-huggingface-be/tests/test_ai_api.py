"""AI endpoints end to end, with Hugging Face and YouTube faked out."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

import app.api.routes as routes
import app.services.summarizer as summarizer
from app.core.config import get_settings
from app.db.session import SessionLocal
from app.main import app
from app.models.video import RateLimitEvent, TranscriptChunk
from app.services.youtube import LoadedTranscript, TranscriptUnavailableError
from tests.conftest import auth_headers


class FakeLLM:
    calls = 0

    def __init__(self, **_: Any) -> None:
        pass

    def invoke(self, *, system: str, user: str, max_tokens: int | None = None) -> str:
        FakeLLM.calls += 1
        if "JSON object" in system:
            return '{"items":[{"front":"Q","back":"A"},{"term":"T","explanation":"E"}]}'
        return "a faithful summary"


class FakeYouTube:
    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        self.fail = False

    def __call__(self, youtube_url: str, **kwargs: Any) -> LoadedTranscript:
        self.requests.append({"url": youtube_url, **kwargs})
        if self.fail:
            raise TranscriptUnavailableError("Transcripts are disabled for this video.")
        language = kwargs.get("translate_to") or "vi"
        chunks = [
            {"chunk_index": index, "start_seconds": index * 120.0, "end_seconds": (index + 1) * 120.0, "text": f"{language} part {index}", "extra_metadata": {}}
            for index in range(3)
        ]
        return LoadedTranscript(source_url=youtube_url, title=None, channel=None, duration_seconds=360, language=language, chunks=chunks)


@pytest.fixture()
def youtube(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeYouTube]:
    fake = FakeYouTube()
    FakeLLM.calls = 0
    monkeypatch.setattr(routes, "load_transcript", fake)
    monkeypatch.setattr(summarizer, "HuggingFaceChatClient", FakeLLM)
    app.dependency_overrides[get_settings] = lambda: get_settings().model_copy(update={"hf_token": "test-token"})
    yield fake
    app.dependency_overrides.pop(get_settings, None)


def _preview_lessons(client: TestClient, session: dict) -> list[dict]:
    headers = auth_headers(session)
    lessons = []
    for course in client.get("/api/marketplace/courses", headers=headers).json():
        detail = client.get(f"/api/marketplace/courses/{course['id']}", headers=headers).json()
        lessons += [lesson for section in detail["sections"] for lesson in section["lessons"] if lesson["is_preview"]]
    return lessons


def _quota_used(user_id: str) -> int:
    with SessionLocal() as db:
        return db.scalar(select(func.count(RateLimitEvent.id)).where(RateLimitEvent.bucket == "ai", RateLimitEvent.key == user_id)) or 0


def test_summary_is_generated_once_then_served_from_storage(client: TestClient, fresh_student: dict, youtube: FakeYouTube) -> None:
    headers = auth_headers(fresh_student)
    lesson = _preview_lessons(client, fresh_student)[0]
    url = f"/api/marketplace/lessons/{lesson['id']}/summary"
    body = {"language": "en", "detail_level": "deep"}

    first = client.post(url, json=body, headers=headers)
    assert first.status_code == 201, first.text
    assert first.json()["content"] == "a faithful summary"
    calls = FakeLLM.calls
    assert calls > 0

    again = client.post(url, json=body, headers=headers)
    assert again.status_code == 200
    assert again.json()["id"] == first.json()["id"]
    assert FakeLLM.calls == calls  # no new Hugging Face calls
    assert _quota_used(fresh_student["user"]["id"]) == 1

    # A student cannot force a new generation; the stored result is returned.
    forced = client.post(url, json={**body, "force": True}, headers=headers)
    assert forced.status_code == 200 and FakeLLM.calls == calls


def test_translation_is_stored_beside_the_original_transcript(client: TestClient, fresh_student: dict, youtube: FakeYouTube) -> None:
    headers = auth_headers(fresh_student)
    lesson = _preview_lessons(client, fresh_student)[1]
    base = f"/api/marketplace/lessons/{lesson['id']}/artifacts"

    original = client.post(base, json={"artifact_type": "flashcards", "language": "en"}, headers=headers)
    assert original.status_code == 201, original.text
    assert original.json()["content"]["items"] == [{"front": "Q", "back": "A", "source_hint": "", "source_chunk": None, "source_time": None}]
    translated = client.post(base, json={"artifact_type": "key_concepts", "language": "en", "translate_to": "en"}, headers=headers)
    assert translated.status_code == 201, translated.text
    assert [request.get("translate_to") for request in youtube.requests] == [None, "en"]

    with SessionLocal() as db:
        languages = db.scalars(select(TranscriptChunk.language).where(TranscriptChunk.video_id == lesson["video_id"])).all()
    assert sorted(set(languages)) == ["en", "vi"]
    assert len(languages) == 6  # both transcripts kept, no duplicates


def test_failed_ai_request_does_not_use_quota(client: TestClient, fresh_student: dict, youtube: FakeYouTube) -> None:
    youtube.fail = True
    headers = auth_headers(fresh_student)
    lesson = _preview_lessons(client, fresh_student)[2]
    response = client.post(f"/api/marketplace/lessons/{lesson['id']}/summary", json={"translate_to": "en"}, headers=headers)
    assert response.status_code == 422
    assert "disabled" in response.json()["detail"]
    assert _quota_used(fresh_student["user"]["id"]) == 0


def test_ai_is_refused_when_all_slots_are_busy(client: TestClient, fresh_student: dict, youtube: FakeYouTube) -> None:
    headers = auth_headers(fresh_student)
    lesson = _preview_lessons(client, fresh_student)[3]
    held = 0
    while routes._ai_slots.acquire(blocking=False):
        held += 1
    try:
        response = client.post(f"/api/marketplace/lessons/{lesson['id']}/summary", json={"detail_level": "brief", "language": "en"}, headers=headers)
    finally:
        for _ in range(held):
            routes._ai_slots.release()
    assert response.status_code == 503
    assert _quota_used(fresh_student["user"]["id"]) == 0


def test_ai_quota_per_user(client: TestClient, fresh_student: dict, youtube: FakeYouTube) -> None:
    headers = auth_headers(fresh_student)
    lessons = _preview_lessons(client, fresh_student)
    statuses = [
        client.post(f"/api/marketplace/lessons/{lesson['id']}/summary", json={"detail_level": "standard", "language": "en", "translate_to": "vi"}, headers=headers).status_code
        for lesson in lessons[:5]
    ]
    # AI_REQUESTS_PER_HOUR is 3 in tests; stored results do not count.
    assert statuses.count(429) >= 1
    assert _quota_used(fresh_student["user"]["id"]) <= 3
