from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import auth_headers, register


def _lessons(detail: dict) -> list[dict]:
    return [lesson for section in detail["sections"] for lesson in section["lessons"]]


def _unenrolled_course(client: TestClient, session: dict) -> dict:
    courses = client.get("/api/marketplace/courses", headers=auth_headers(session)).json()
    summary = next(course for course in courses if not course["enrolled"])
    return client.get(f"/api/marketplace/courses/{summary['id']}", headers=auth_headers(session)).json()


def test_public_health_is_minimal(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    assert set(response.json()) == {"status", "app_name"}


def test_system_status_requires_login(client: TestClient, fresh_student: dict) -> None:
    assert client.get("/api/system/status").status_code == 401
    response = client.get("/api/system/status", headers=auth_headers(fresh_student))
    assert response.status_code == 200
    assert response.json()["database"] in {"sqlite", "postgres"}
    assert response.json()["ai_provider"] == "huggingface"
    assert response.json()["hf_configured"] is False
    assert response.json()["hf_allowed_models"] == [response.json()["hf_model"]]


def test_login_rejects_wrong_password(client: TestClient) -> None:
    response = client.post("/api/auth/login", json={"email": "nobody@learners.io", "password": "wrong-password"})
    assert response.status_code == 401


def test_register_then_me(client: TestClient) -> None:
    response = client.post(
        "/api/auth/register",
        json={"name": "New Student", "email": "Mixed.Case@Learners.IO", "password": "Password123"},
    )
    assert response.status_code == 201, response.text
    session = response.json()
    assert session["user"]["email"] == "mixed.case@learners.io"
    assert session["user"]["role"] == "student"

    me = client.get("/api/auth/me", headers=auth_headers(session))
    assert me.status_code == 200

    duplicate = client.post(
        "/api/auth/register",
        json={"name": "Again", "email": "mixed.case@learners.io", "password": "Password123"},
    )
    assert duplicate.status_code == 409


def test_register_ignores_requested_role(client: TestClient) -> None:
    response = client.post(
        "/api/auth/register",
        json={"name": "Sneaky", "email": "sneaky@learners.io", "password": "Password123", "role": "admin"},
    )
    assert response.status_code == 201
    assert response.json()["user"]["role"] == "student"


def test_register_rejects_invalid_email(client: TestClient) -> None:
    response = client.post("/api/auth/register", json={"name": "Bad", "email": "not-an-email", "password": "Password123"})
    assert response.status_code == 422


def test_login_is_rate_limited(client: TestClient) -> None:
    session = register(client, password="Correct-Password-1")
    email = session["user"]["email"]
    for _ in range(3):
        assert client.post("/api/auth/login", json={"email": email, "password": "Wrong-Password-1"}).status_code == 401
    blocked = client.post("/api/auth/login", json={"email": email, "password": "Correct-Password-1"})
    assert blocked.status_code == 429
    assert "Retry-After" in blocked.headers


def test_logout_revokes_tokens(client: TestClient, fresh_student: dict) -> None:
    headers = auth_headers(fresh_student)
    assert client.get("/api/auth/me", headers=headers).status_code == 200
    assert client.post("/api/auth/logout", headers=headers).status_code == 204
    assert client.get("/api/auth/me", headers=headers).status_code == 401


def test_protected_routes_require_token(client: TestClient) -> None:
    for method, path in [
        ("GET", "/api/auth/me"),
        ("GET", "/api/marketplace/courses"),
        ("GET", "/api/admin/users"),
        ("GET", "/api/videos"),
        ("POST", "/api/transcripts"),
        ("POST", "/api/summaries"),
        ("POST", "/api/study-artifacts"),
    ]:
        response = client.request(method, path, json={})
        assert response.status_code == 401, (method, path, response.status_code)


def test_user_list_is_admin_only(client: TestClient, student: dict, admin: dict) -> None:
    assert client.get("/api/admin/users", headers=auth_headers(student)).status_code == 403
    response = client.get("/api/admin/users", headers=auth_headers(admin))
    assert response.status_code == 200
    assert any(user["role"] == "admin" for user in response.json())


def test_video_tools_are_staff_only(client: TestClient, fresh_student: dict, instructor: dict) -> None:
    assert client.get("/api/videos", headers=auth_headers(fresh_student)).status_code == 403
    assert client.get("/api/videos", headers=auth_headers(instructor)).status_code == 200


def test_admin_can_change_role(client: TestClient, admin: dict, fresh_student: dict) -> None:
    user_id = fresh_student["user"]["id"]
    assert client.post(f"/api/admin/users/{user_id}/role", json={"role": "instructor"}, headers=auth_headers(fresh_student)).status_code == 403

    response = client.post(f"/api/admin/users/{user_id}/role", json={"role": "instructor"}, headers=auth_headers(admin))
    assert response.status_code == 200
    assert response.json()["role"] == "instructor"
    # The old token carried the old role, so it no longer works.
    assert client.get("/api/auth/me", headers=auth_headers(fresh_student)).status_code == 401


def test_catalog_search_and_pagination(client: TestClient, student: dict) -> None:
    headers = auth_headers(student)
    courses = client.get("/api/marketplace/courses", headers=headers).json()
    assert len(courses) >= 3
    assert all(course["lesson_count"] > 0 for course in courses)
    assert isinstance(courses[0]["price"], float)

    filtered = client.get("/api/marketplace/courses", params={"q": "python"}, headers=headers).json()
    assert filtered
    assert all("python" in (c["title"] + c["subtitle"] + c["category"]).lower() for c in filtered)

    wildcard = client.get("/api/marketplace/courses", params={"q": "%"}, headers=headers).json()
    assert wildcard == []

    page = client.get("/api/marketplace/courses", params={"limit": 1, "offset": 1}, headers=headers).json()
    assert [course["id"] for course in page] == [courses[1]["id"]]


def test_student_cannot_act_for_another_user(client: TestClient, student: dict, admin: dict) -> None:
    response = client.get("/api/marketplace/courses", params={"user_id": admin["user"]["id"]}, headers=auth_headers(student))
    assert response.status_code == 403


def test_locked_lessons_hide_video_until_enrolled(client: TestClient, fresh_student: dict) -> None:
    headers = auth_headers(fresh_student)
    detail = _unenrolled_course(client, fresh_student)
    lessons = _lessons(detail)
    locked = [lesson for lesson in lessons if not lesson["is_preview"]]
    previews = [lesson for lesson in lessons if lesson["is_preview"]]
    assert locked and previews
    assert all(lesson["locked"] and lesson["youtube_url"] is None for lesson in locked)
    assert all(not lesson["locked"] and lesson["youtube_url"] for lesson in previews)

    assert client.get(f"/api/marketplace/lessons/{locked[0]['id']}/study-state", headers=headers).status_code == 403
    assert client.get(f"/api/marketplace/lessons/{previews[0]['id']}/study-state", headers=headers).status_code == 200
    blocked_ai = client.post(f"/api/marketplace/lessons/{locked[0]['id']}/summary", json={}, headers=headers)
    assert blocked_ai.status_code == 403

    user_id = fresh_student["user"]["id"]
    progress = client.post("/api/marketplace/progress", json={"user_id": user_id, "lesson_id": locked[0]["id"]}, headers=headers)
    assert progress.status_code == 403

    enroll = client.post("/api/marketplace/enrollments", json={"user_id": user_id, "course_id": detail["id"]}, headers=headers)
    assert enroll.status_code == 201
    unlocked = client.get(f"/api/marketplace/courses/{detail['id']}", headers=headers).json()
    assert all(not lesson["locked"] and lesson["youtube_url"] for lesson in _lessons(unlocked))


def test_instructor_sees_own_course_unlocked(client: TestClient, instructor: dict) -> None:
    headers = auth_headers(instructor)
    courses = client.get("/api/marketplace/courses", headers=headers).json()
    own = next(course for course in courses if course["instructor"]["id"] == instructor["user"]["id"])
    detail = client.get(f"/api/marketplace/courses/{own['id']}", headers=headers).json()
    assert all(not lesson["locked"] for lesson in _lessons(detail))


def test_enroll_and_complete_lesson_updates_progress(client: TestClient, fresh_student: dict) -> None:
    headers = auth_headers(fresh_student)
    user_id = fresh_student["user"]["id"]
    detail = _unenrolled_course(client, fresh_student)
    students_before = detail["students_count"]

    enrollment = client.post("/api/marketplace/enrollments", json={"user_id": user_id, "course_id": detail["id"]}, headers=headers)
    assert enrollment.status_code == 201, enrollment.text
    again = client.post("/api/marketplace/enrollments", json={"user_id": user_id, "course_id": detail["id"]}, headers=headers)
    assert again.status_code == 200
    assert again.json()["id"] == enrollment.json()["id"]

    refreshed = client.get(f"/api/marketplace/courses/{detail['id']}", headers=headers).json()
    assert refreshed["enrolled"] is True
    assert refreshed["students_count"] == students_before + 1

    lessons = _lessons(refreshed)
    progress = client.post(
        "/api/marketplace/progress",
        json={"user_id": user_id, "lesson_id": lessons[0]["id"], "completed": True},
        headers=headers,
    )
    assert progress.status_code == 200, progress.text
    body = progress.json()
    assert body["status"] == "completed"
    assert body["completed_at"] is not None
    assert body["course_progress_percent"] == round(1 / len(lessons) * 100, 2)

    # A completed lesson is not reset by a later partial update.
    later = client.post(
        "/api/marketplace/progress",
        json={"user_id": user_id, "lesson_id": lessons[0]["id"], "completed": False, "progress_percent": 10},
        headers=headers,
    )
    assert later.json()["status"] == "completed"


def test_ai_rejects_unknown_model_and_missing_key(client: TestClient, fresh_student: dict) -> None:
    headers = auth_headers(fresh_student)
    preview = next(lesson for lesson in _lessons(_unenrolled_course(client, fresh_student)) if lesson["is_preview"])
    url = f"/api/marketplace/lessons/{preview['id']}/summary"

    not_allowed = client.post(url, json={"model_name": "some-org/expensive-405B"}, headers=headers)
    assert not_allowed.status_code == 422
    assert "not allowed" in not_allowed.json()["detail"]

    missing_key = client.post(url, json={}, headers=headers)
    assert missing_key.status_code == 400
    assert "HF_TOKEN" in missing_key.json()["detail"]


def test_unknown_course_returns_404(client: TestClient, student: dict) -> None:
    assert client.get("/api/marketplace/courses/does-not-exist", headers=auth_headers(student)).status_code == 404
