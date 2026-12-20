from __future__ import annotations

import time
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.core.config import Settings
from app.services.auth import create_access_token, decode_access_token, hash_password, password_needs_rehash, verify_password


def _settings(**overrides: object) -> Settings:
    values = {"SECRET_KEY": "unit-test-secret-key-0123456789abcdef", "ACCESS_TOKEN_EXPIRE_MINUTES": 5}
    values.update(overrides)
    return Settings(**values)


def _user(token_version: int = 0) -> SimpleNamespace:
    return SimpleNamespace(id="user-1", email="a@example.com", role="student", token_version=token_version)


def test_password_hash_round_trip() -> None:
    hashed = hash_password("Correct horse 1")
    assert hashed.startswith("pbkdf2_sha256$")
    assert verify_password("Correct horse 1", hashed)
    assert not verify_password("wrong password", hashed)


def test_old_hashes_still_verify_and_need_rehash() -> None:
    old = hash_password("legacy-password", iterations=240_000)
    assert verify_password("legacy-password", old)
    assert password_needs_rehash(old)
    assert not password_needs_rehash(hash_password("new-password"))


def test_password_hash_uses_random_salt() -> None:
    assert hash_password("same-password") != hash_password("same-password")


@pytest.mark.parametrize("stored", [None, "", "not-a-hash", "md5$1$abc$def", "pbkdf2_sha256$x$abc$def"])
def test_verify_password_rejects_malformed_hashes(stored: str | None) -> None:
    assert not verify_password("anything", stored)


def test_token_round_trip() -> None:
    settings = _settings()
    payload = decode_access_token(create_access_token(_user(), settings), settings)
    assert payload["sub"] == "user-1"
    assert payload["role"] == "student"
    assert payload["ver"] == 0
    assert "email" not in payload


def test_token_signed_with_other_key_is_rejected() -> None:
    token = create_access_token(_user(), _settings(SECRET_KEY="another-secret-key-0123456789abcdef"))
    with pytest.raises(HTTPException) as error:
        decode_access_token(token, _settings())
    assert error.value.status_code == 401


def test_tampered_token_is_rejected() -> None:
    settings = _settings()
    payload, signature = create_access_token(_user(), settings).split(".")
    with pytest.raises(HTTPException):
        decode_access_token(f"{payload}x.{signature}", settings)


def test_expired_token_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = _settings()
    token = create_access_token(_user(), settings)
    monkeypatch.setattr(time, "time", lambda: 10**12)
    with pytest.raises(HTTPException) as error:
        decode_access_token(token, settings)
    assert error.value.detail == "Token expired."


def test_placeholder_secret_is_refused_outside_development() -> None:
    with pytest.raises(RuntimeError):
        Settings(ENVIRONMENT="production", SECRET_KEY="change-me-in-production").validate_runtime()
    Settings(ENVIRONMENT="development", SECRET_KEY="change-me-in-production").validate_runtime()
    Settings(ENVIRONMENT="production", SECRET_KEY="x" * 40).validate_runtime()


def test_placeholder_secret_becomes_random_in_local_environments() -> None:
    first = Settings(ENVIRONMENT="development", SECRET_KEY="change-me-in-production")
    second = Settings(ENVIRONMENT="development", SECRET_KEY="change-me-in-production")
    assert first.secret_key_is_ephemeral and first.secret_key != "change-me-in-production"
    assert first.secret_key != second.secret_key
    assert Settings(ENVIRONMENT="development", SECRET_KEY="y" * 40).secret_key == "y" * 40


def test_environment_defaults_to_production() -> None:
    # A forgotten ENVIRONMENT must not enable demo accounts or a placeholder SECRET_KEY.
    assert Settings.model_fields["environment"].default == "production"
