"""The Hugging Face map-reduce pipeline and the transcript loader, with the network faked out."""

from __future__ import annotations

import sys
import threading
from types import SimpleNamespace
from typing import Any

import pytest

import app.services.summarizer as summarizer
from app.core.config import Settings
from app.services import youtube


class FakeHuggingFaceClient:
    """Records prompts and answers like a chat model would."""

    calls: list[dict[str, str]] = []
    lock = threading.Lock()

    def __init__(self, *, settings: Settings, model: str, temperature: float) -> None:
        self.model = model

    def invoke(self, *, system: str, user: str, max_tokens: int | None = None) -> str:
        with self.lock:
            self.calls.append({"system": system, "user": user})
            count = len(self.calls)
        if "JSON object" in system:
            return (
                '```json\n{"type":"flashcards","items":['
                '{"front":"Q","back":"A","source_chunk":25,"source_time":"48:00-50:00"},'
                '{"front":"missing back"}]}\n```'
            )
        return f"note-{count}"


@pytest.fixture()
def fake_client(monkeypatch: pytest.MonkeyPatch) -> type[FakeHuggingFaceClient]:
    FakeHuggingFaceClient.calls = []
    monkeypatch.setattr(summarizer, "HuggingFaceChatClient", FakeHuggingFaceClient)
    return FakeHuggingFaceClient


def _chunks(count: int) -> list[SimpleNamespace]:
    return [
        SimpleNamespace(chunk_index=index, start_seconds=index * 120.0, end_seconds=(index + 1) * 120.0, text=f"Transcript content {index + 1}")
        for index in range(count)
    ]


def _settings(**overrides: Any) -> Settings:
    values = {"HF_TOKEN": "test-token", "HF_REDUCE_BATCH_SIZE": 4, "HF_MAX_MAP_CALLS": 24, "HF_MAX_CONCURRENCY": 4, **overrides}
    return Settings(_env_file=None, **values)


def _mapped(calls: list[dict[str, str]]) -> list[str]:
    return [call["user"] for call in calls if "TRANSCRIPT:" in call["user"]]


def test_every_transcript_chunk_is_mapped(fake_client: type[FakeHuggingFaceClient]) -> None:
    settings = _settings()
    artifact, model = summarizer.generate_study_artifact(
        settings=settings, chunks=_chunks(25), artifact_type="flashcards", language="en", temperature=0.1, model_name=None
    )

    mapped = _mapped(fake_client.calls)
    assert len(mapped) <= settings.hf_max_map_calls
    joined = "\n".join(mapped)
    assert all(f"Transcript content {index}\n" in joined + "\n" for index in range(1, 26))
    assert any("Nguồn: chunks 1-2\n" in prompt for prompt in mapped)
    assert any("Nguồn: chunk 25\n" in prompt for prompt in mapped)
    assert any(call["user"].startswith("Reduce level 1") for call in fake_client.calls)
    assert artifact == {
        "type": "flashcards",
        "items": [{"front": "Q", "back": "A", "source_hint": "", "source_chunk": 25, "source_time": "48:00-50:00"}],
    }
    assert model == settings.hf_model


def test_summary_runs_map_reduce_then_one_final_call(fake_client: type[FakeHuggingFaceClient]) -> None:
    settings = _settings(HF_MAX_MAP_CALLS=6, HF_REDUCE_BATCH_SIZE=3)
    content, model = summarizer.summarize_transcript(
        settings=settings, chunks=_chunks(30), language="vi", detail_level="brief", temperature=0.2, model_name=None
    )

    assert len(_mapped(fake_client.calls)) == 6  # 30 chunks merged into 6 groups of 5
    reduce_calls = [call for call in fake_client.calls if call["user"].startswith("Reduce level")]
    assert len(reduce_calls) == 2  # 6 notes -> 2 merged notes, which fit in the final prompt
    assert "SOURCE NOTES" in fake_client.calls[-1]["user"]
    assert content.startswith("note-")
    assert model == settings.hf_model


def test_pipeline_refuses_models_outside_the_allowlist(fake_client: type[FakeHuggingFaceClient]) -> None:
    with pytest.raises(summarizer.LLMModelNotAllowedError):
        summarizer.summarize_transcript(
            settings=_settings(), chunks=_chunks(2), language="en", detail_level="brief", temperature=0.2, model_name="org/other"
        )
    assert fake_client.calls == []


def test_ensure_provider_ready_needs_a_token() -> None:
    with pytest.raises(summarizer.LLMNotConfiguredError):
        summarizer.ensure_provider_ready(Settings(_env_file=None), None)
    assert summarizer.ensure_provider_ready(_settings(), None) == "Qwen/Qwen2.5-7B-Instruct"


def test_client_errors_do_not_leak_provider_details(monkeypatch: pytest.MonkeyPatch) -> None:
    class Boom(Exception):
        pass

    class FailingInferenceClient:
        def __init__(self, **_: Any) -> None:
            pass

        def chat_completion(self, **_: Any) -> Any:
            raise Boom("401 for url https://router.huggingface.co/... token=hf_secret")

    monkeypatch.setitem(sys.modules, "huggingface_hub", SimpleNamespace(InferenceClient=FailingInferenceClient))
    client = summarizer.HuggingFaceChatClient(settings=_settings(), model="m", temperature=0)
    with pytest.raises(summarizer.LLMRequestError) as error:
        client.invoke(system="s", user="u")
    assert "hf_secret" not in str(error.value)
    assert "Boom" in str(error.value)


class _FakeTranscript:
    def __init__(self, language_code: str, *, translatable: bool = True) -> None:
        self.language_code = language_code
        self.translatable = translatable
        self.translated_to: str | None = None

    def translate(self, language_code: str) -> _FakeTranscript:
        from youtube_transcript_api import NotTranslatable

        if not self.translatable:
            raise NotTranslatable("abc")
        translated = _FakeTranscript(language_code)
        translated.translated_to = language_code
        return translated

    def fetch(self) -> SimpleNamespace:
        snippets = [SimpleNamespace(text="Xin chào", start=0.0, duration=3.0), SimpleNamespace(text="thế giới", start=130.0, duration=2.0)]
        return SimpleNamespace(language_code=self.language_code, snippets=snippets)


class _FakeTranscriptList:
    def __init__(self, transcript: _FakeTranscript) -> None:
        self.transcript = transcript
        self.requested: list[str] | None = None

    def find_transcript(self, languages: list[str]) -> _FakeTranscript:
        self.requested = list(languages)
        return self.transcript

    def __iter__(self):
        return iter([self.transcript])


def _patch_youtube(monkeypatch: pytest.MonkeyPatch, transcript_list: _FakeTranscriptList) -> None:
    class FakeApi:
        def __init__(self, **_: Any) -> None:
            pass

        def list(self, video_id: str) -> _FakeTranscriptList:
            return transcript_list

    import youtube_transcript_api

    monkeypatch.setattr(youtube_transcript_api, "YouTubeTranscriptApi", FakeApi)
    monkeypatch.setattr(youtube, "_iter_snippets", lambda fetched: iter(fetched.snippets))


def test_language_priority_and_translation_are_applied(monkeypatch: pytest.MonkeyPatch) -> None:
    transcript_list = _FakeTranscriptList(_FakeTranscript("en"))
    _patch_youtube(monkeypatch, transcript_list)

    loaded = youtube.load_transcript(
        "https://youtu.be/x7X9w_GIm1s",
        add_video_info=False,
        chunked=True,
        chunk_size_seconds=120,
        preferred_languages=["en", "vi"],
        translate_to="vi",
    )

    assert transcript_list.requested == ["en", "vi"]
    assert loaded.language == "vi"
    assert loaded.source_url == "https://www.youtube.com/watch?v=x7X9w_GIm1s"
    assert [chunk["text"] for chunk in loaded.chunks] == ["Xin chào", "thế giới"]


def test_no_translation_when_track_already_matches(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_youtube(monkeypatch, _FakeTranscriptList(_FakeTranscript("vi", translatable=False)))
    loaded = youtube.load_transcript("x7X9w_GIm1s", add_video_info=False, chunked=False, chunk_size_seconds=120, translate_to="vi")
    assert loaded.language == "vi"
    assert len(loaded.chunks) == 1


def test_untranslatable_track_gives_a_clear_error(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_youtube(monkeypatch, _FakeTranscriptList(_FakeTranscript("en", translatable=False)))
    with pytest.raises(youtube.TranscriptUnavailableError, match="cannot be translated"):
        youtube.load_transcript("x7X9w_GIm1s", add_video_info=False, chunked=True, chunk_size_seconds=120, translate_to="vi")
