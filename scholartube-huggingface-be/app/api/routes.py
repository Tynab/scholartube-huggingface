from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol, TypeVar

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, selectinload

from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.models.learning import Course, CourseSection, Enrollment, Lesson, LessonProgress, User
from app.models.video import StudyArtifact, Summary, TranscriptChunk, Video
from app.schemas.learning import (
    AuthLoginCreate,
    AuthRegisterCreate,
    AuthTokenRead,
    CourseDetailRead,
    CourseListRead,
    EnrollmentCreate,
    EnrollmentRead,
    LessonArtifactCreate,
    LessonRead,
    LessonStudyStateRead,
    LessonSummaryCreate,
    ProgressRead,
    ProgressUpdate,
    SectionRead,
    UserRead,
    UserRoleUpdate,
)
from app.schemas.video import (
    HealthRead,
    StudyArtifactCreate,
    StudyArtifactRead,
    SummaryCreate,
    SummaryRead,
    SystemStatusRead,
    TranscriptLoadCreate,
    VideoDetailRead,
    VideoRead,
)
from app.services import rate_limit
from app.services.auth import (
    DUMMY_PASSWORD_HASH,
    create_access_token,
    get_current_user,
    hash_password,
    password_needs_rehash,
    require_roles,
    verify_password,
)
from app.services.summarizer import (
    LLMModelNotAllowedError,
    LLMNotConfiguredError,
    LLMRequestError,
    TranscriptText,
    ensure_provider_ready,
    generate_study_artifact,
    snapshot_chunks,
    summarize_transcript,
)
from app.services.youtube import (
    InvalidYouTubeUrlError,
    LoadedTranscript,
    TranscriptUnavailableError,
    load_transcript,
    normalize_youtube_url,
)

logger = logging.getLogger(__name__)

router = APIRouter()

T = TypeVar("T")

require_admin = require_roles("admin")
require_staff = require_roles("instructor", "admin")


# --- System -----------------------------------------------------------------------------


@router.get("/health", response_model=HealthRead)
def health(settings: Settings = Depends(get_settings), db: Session = Depends(get_db)) -> dict:
    """Liveness and database readiness (used by the Docker health check). Configuration stays private."""
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Database is not ready.") from exc
    return {"status": "ok", "app_name": settings.app_name}


@router.get("/system/status", response_model=SystemStatusRead)
def system_status(
    settings: Settings = Depends(get_settings),
    _current_user: User = Depends(get_current_user),
) -> dict:
    return settings.system_status


# --- Auth -------------------------------------------------------------------------------


@router.post("/auth/register", response_model=AuthTokenRead, status_code=status.HTTP_201_CREATED)
def register(
    payload: AuthRegisterCreate,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthTokenRead:
    # Hashing a password is deliberately slow, so sign-ups are limited per client IP.
    rate_limit.consume(
        db,
        bucket="register",
        key=_client_ip(request),
        limit=settings.register_max_per_hour,
        window=timedelta(hours=1),
        message="Too many sign-ups from this address. Try again later.",
    )
    email = str(payload.email).strip().lower()
    if db.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email is already registered.")

    user = User(
        name=payload.name.strip(),
        email=email,
        role="student",
        avatar_url=None,
        password_hash=hash_password(payload.password),
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email is already registered.") from exc
    db.refresh(user)
    return AuthTokenRead(access_token=create_access_token(user), user=UserRead.model_validate(user))


@router.post("/auth/login", response_model=AuthTokenRead)
def login(
    payload: AuthLoginCreate,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthTokenRead:
    email = payload.email.strip().lower()
    client_ip = _client_ip(request)
    window = timedelta(minutes=settings.login_window_minutes)
    message = "Too many failed sign-in attempts. Try again later."
    # Each attempt is counted before the password is checked (so parallel guesses are counted too)
    # and given back when it succeeds, so only failures add up: per IP and email, and per IP overall.
    attempts = [
        rate_limit.consume(db, bucket="login", key=f"{client_ip}|{email}", limit=settings.login_max_attempts, window=window, message=message)
    ]
    try:
        attempts.append(
            rate_limit.consume(db, bucket="login-ip", key=client_ip, limit=settings.login_max_attempts_per_ip, window=window, message=message)
        )
    except HTTPException:
        rate_limit.release(db, attempts[0])
        raise

    user = db.scalar(select(User).where(User.email == email))
    # Unknown emails are checked against a dummy hash so that timing does not reveal which emails exist.
    if not verify_password(payload.password, user.password_hash if user else DUMMY_PASSWORD_HASH) or not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password.")

    for attempt in attempts:
        rate_limit.release(db, attempt)

    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(payload.password)
        db.commit()
    return AuthTokenRead(access_token=create_access_token(user), user=UserRead.model_validate(user))


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)) -> None:
    """Sign out everywhere: every token issued before this call stops working."""
    db.execute(update(User).where(User.id == current_user.id).values(token_version=User.token_version + 1))
    db.commit()


@router.get("/auth/me", response_model=UserRead)
def me(current_user: User = Depends(get_current_user)) -> User:
    return current_user


# --- Admin ------------------------------------------------------------------------------


@router.get("/admin/users", response_model=list[UserRead])
def list_users(
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[User]:
    return list(db.scalars(select(User).order_by(User.role, User.name).limit(limit).offset(offset)).all())


@router.post("/admin/users/{user_id}/role", response_model=UserRead)
def update_user_role(
    user_id: str,
    payload: UserRoleUpdate,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
) -> User:
    user = _require_user(db, user_id)
    if user.id == admin.id and payload.role != "admin":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Admins cannot remove their own admin role.")
    if user.role != payload.role:
        user.role = payload.role
        user.token_version += 1  # tokens carry the role, so the user signs in again
        db.commit()
    db.refresh(user)
    return user


# --- Marketplace ------------------------------------------------------------------------


@router.get("/marketplace/courses", response_model=list[CourseListRead])
def list_courses(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    user_id: str | None = Query(default=None),
    category: str | None = Query(default=None, max_length=80),
    q: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> list[CourseListRead]:
    effective_user_id = user_id or current_user.id
    _authorize_user_action(current_user, effective_user_id)

    query = select(Course).options(selectinload(Course.instructor), selectinload(Course.sections).selectinload(CourseSection.lessons))

    if category and category != "all":
        query = query.where(Course.category == category)
    if q and q.strip():
        pattern = _like_pattern(q)
        query = query.where(
            Course.title.ilike(pattern, escape="/") | Course.subtitle.ilike(pattern, escape="/") | Course.category.ilike(pattern, escape="/")
        )

    query = query.order_by(Course.rating.desc(), Course.students_count.desc(), Course.id).limit(limit).offset(offset)
    courses = list(db.scalars(query).unique().all())
    enrollments = _enrollment_map(db, effective_user_id)
    return [_course_to_list_read(course, enrollments.get(course.id)) for course in courses]


@router.get("/marketplace/courses/{course_id}", response_model=CourseDetailRead)
def get_course(
    course_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    user_id: str | None = Query(default=None),
) -> CourseDetailRead:
    effective_user_id = user_id or current_user.id
    _authorize_user_action(current_user, effective_user_id)

    course = db.scalar(_course_detail_query(course_id))
    if not course:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Course not found.")
    enrollment = _enrollment_map(db, effective_user_id).get(course.id)
    full_access = enrollment is not None or _manages_course(current_user, course)
    return _course_to_detail_read(course, enrollment, full_access=full_access)


@router.post("/marketplace/enrollments", response_model=EnrollmentRead, status_code=status.HTTP_201_CREATED)
def create_enrollment(
    payload: EnrollmentCreate,
    response: Response,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Enrollment:
    # Enrollment is free for now; connect a payment provider here before charging for courses.
    _authorize_user_action(current_user, payload.user_id)
    _require_user(db, payload.user_id)
    if not db.get(Course, payload.course_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Course not found.")

    existing = _find_enrollment(db, user_id=payload.user_id, course_id=payload.course_id)
    if existing:
        response.status_code = status.HTTP_200_OK
        return existing

    enrollment = Enrollment(user_id=payload.user_id, course_id=payload.course_id, status="active", progress_percent=0)
    db.add(enrollment)
    try:
        db.flush()
    except IntegrityError:
        # A concurrent request created the same enrollment first.
        db.rollback()
        existing = _find_enrollment(db, user_id=payload.user_id, course_id=payload.course_id)
        if existing:
            response.status_code = status.HTTP_200_OK
            return existing
        raise

    db.execute(update(Course).where(Course.id == payload.course_id).values(students_count=Course.students_count + 1))
    db.commit()
    db.refresh(enrollment)
    return enrollment


@router.post("/marketplace/progress", response_model=ProgressRead)
def update_progress(
    payload: ProgressUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ProgressRead:
    _authorize_user_action(current_user, payload.user_id)
    _require_user(db, payload.user_id)
    lesson = db.scalar(_lesson_detail_query(payload.lesson_id))
    if not lesson:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lesson not found.")

    course = lesson.section.course
    # Locking the enrollment row serializes progress updates of one user in one course, so the
    # course percentage below always counts every completed lesson (no lost updates).
    enrollment = _find_enrollment(db, user_id=payload.user_id, course_id=course.id, for_update=True)
    if not enrollment:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Enroll in this course before tracking progress.")

    progress = db.scalar(select(LessonProgress).where(LessonProgress.user_id == payload.user_id, LessonProgress.lesson_id == payload.lesson_id))
    if not progress:
        progress = LessonProgress(user_id=payload.user_id, lesson_id=payload.lesson_id, status="in_progress", progress_percent=0)
        db.add(progress)

    if progress.status != "completed":  # a completed lesson stays completed
        completed = payload.completed or payload.progress_percent >= 100
        progress.progress_percent = 100 if completed else max(progress.progress_percent or 0, payload.progress_percent)
        progress.status = "completed" if completed else "in_progress"
        progress.completed_at = datetime.now(UTC) if completed else None
    db.flush()

    enrollment.progress_percent = _calculate_course_progress(db, user_id=payload.user_id, course=course)
    db.commit()
    db.refresh(progress)

    return ProgressRead.model_validate(progress).model_copy(update={"course_progress_percent": enrollment.progress_percent})


@router.get("/marketplace/lessons/{lesson_id}/study-state", response_model=LessonStudyStateRead)
def get_lesson_study_state(
    lesson_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    language: str = Query(default="vi", pattern="^(vi|en)$"),
) -> LessonStudyStateRead:
    lesson = _require_lesson_access(db, current_user, lesson_id)
    return LessonStudyStateRead(
        lesson_id=lesson.id,
        summary=_latest_summary(db, lesson.video_id, language),
        key_concepts=_latest_artifact(db, lesson.video_id, "key_concepts", language),
        flashcards=_latest_artifact(db, lesson.video_id, "flashcards", language),
    )


@router.post("/marketplace/lessons/{lesson_id}/summary", response_model=SummaryRead, status_code=status.HTTP_201_CREATED)
def create_lesson_summary(
    lesson_id: str,
    payload: LessonSummaryCreate,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    current_user: User = Depends(get_current_user),
) -> Summary:
    lesson = _require_lesson_access(db, current_user, lesson_id)
    model = _run_ai(lambda: ensure_provider_ready(settings, payload.model_name))
    if not (payload.force and _manages_course(current_user, lesson.section.course)):
        cached = _latest_summary(db, lesson.video_id, payload.language, detail_level=payload.detail_level, model_name=model)
        if cached:
            response.status_code = status.HTTP_200_OK
            return cached

    video_id, youtube_url = lesson.video_id, lesson.youtube_url
    with _ai_slot(), _ai_budget(db, settings, current_user):
        video_id, chunks = _transcript_for(db, settings, video_id=video_id, youtube_url=youtube_url, options=_TranscriptOptions.from_payload(payload))
        content, model = _run_ai(
            lambda: summarize_transcript(
                settings=settings,
                chunks=chunks,
                language=payload.language,
                detail_level=payload.detail_level,
                temperature=payload.temperature,
                model_name=model,
            )
        )
    return _save(db, Summary(video_id=video_id, language=payload.language, detail_level=payload.detail_level, content=content, model_name=model))


@router.post("/marketplace/lessons/{lesson_id}/artifacts", response_model=StudyArtifactRead, status_code=status.HTTP_201_CREATED)
def create_lesson_artifact(
    lesson_id: str,
    payload: LessonArtifactCreate,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    current_user: User = Depends(get_current_user),
) -> StudyArtifact:
    lesson = _require_lesson_access(db, current_user, lesson_id)
    model = _run_ai(lambda: ensure_provider_ready(settings, payload.model_name))
    if not (payload.force and _manages_course(current_user, lesson.section.course)):
        cached = _latest_artifact(db, lesson.video_id, payload.artifact_type, payload.language, model_name=model)
        if cached:
            response.status_code = status.HTTP_200_OK
            return cached

    video_id, youtube_url = lesson.video_id, lesson.youtube_url
    with _ai_slot(), _ai_budget(db, settings, current_user):
        video_id, chunks = _transcript_for(db, settings, video_id=video_id, youtube_url=youtube_url, options=_TranscriptOptions.from_payload(payload))
        content, model = _run_ai(
            lambda: generate_study_artifact(
                settings=settings,
                chunks=chunks,
                artifact_type=payload.artifact_type,
                language=payload.language,
                temperature=payload.temperature,
                model_name=model,
            )
        )
    return _save(
        db,
        StudyArtifact(video_id=video_id, artifact_type=payload.artifact_type, language=payload.language, content=content, model_name=model),
    )


# --- Video tools (instructors and admins) -----------------------------------------------


@router.get("/videos", response_model=list[VideoRead])
def list_videos(
    db: Session = Depends(get_db),
    _staff: User = Depends(require_staff),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> list[Video]:
    return list(db.scalars(select(Video).order_by(Video.created_at.desc(), Video.id).limit(limit).offset(offset)).all())


@router.get("/videos/{video_id}", response_model=VideoDetailRead)
def get_video(
    video_id: str,
    db: Session = Depends(get_db),
    _staff: User = Depends(require_staff),
) -> Video:
    return _require_video_detail(db, video_id)


@router.post("/transcripts", response_model=VideoDetailRead, status_code=status.HTTP_201_CREATED)
def create_transcript(
    payload: TranscriptLoadCreate,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _staff: User = Depends(require_staff),
) -> Video:
    url = _normalized_url_or_422(payload.youtube_url)
    video_id = _fetch_and_store_transcript(
        db,
        settings,
        video_id=None,
        youtube_url=url,
        add_video_info=payload.add_video_info,
        chunked=payload.chunked,
        options=_TranscriptOptions.from_payload(payload),
    )
    return _require_video_detail(db, video_id)


@router.post("/summaries", response_model=SummaryRead, status_code=status.HTTP_201_CREATED)
def create_summary(
    payload: SummaryCreate,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    staff: User = Depends(require_staff),
) -> Summary:
    model = _run_ai(lambda: ensure_provider_ready(settings, payload.model_name))
    video_id, youtube_url = _resolve_video(db, video_id=payload.video_id, youtube_url=payload.youtube_url)
    if video_id and not payload.force:
        cached = _latest_summary(db, video_id, payload.language, detail_level=payload.detail_level, model_name=model)
        if cached:
            response.status_code = status.HTTP_200_OK
            return cached

    with _ai_slot(), _ai_budget(db, settings, staff):
        options = _TranscriptOptions.from_payload(payload)
        video_id, chunks = _transcript_for(db, settings, video_id=video_id, youtube_url=youtube_url, options=options)
        content, model = _run_ai(
            lambda: summarize_transcript(
                settings=settings,
                chunks=chunks,
                language=payload.language,
                detail_level=payload.detail_level,
                temperature=payload.temperature,
                model_name=model,
            )
        )
    return _save(db, Summary(video_id=video_id, language=payload.language, detail_level=payload.detail_level, content=content, model_name=model))


@router.post("/study-artifacts", response_model=StudyArtifactRead, status_code=status.HTTP_201_CREATED)
def create_study_artifact(
    payload: StudyArtifactCreate,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    staff: User = Depends(require_staff),
) -> StudyArtifact:
    model = _run_ai(lambda: ensure_provider_ready(settings, payload.model_name))
    video_id, youtube_url = _resolve_video(db, video_id=payload.video_id, youtube_url=payload.youtube_url)
    if video_id and not payload.force:
        cached = _latest_artifact(db, video_id, payload.artifact_type, payload.language, model_name=model)
        if cached:
            response.status_code = status.HTTP_200_OK
            return cached

    with _ai_slot(), _ai_budget(db, settings, staff):
        options = _TranscriptOptions.from_payload(payload)
        video_id, chunks = _transcript_for(db, settings, video_id=video_id, youtube_url=youtube_url, options=options)
        content, model = _run_ai(
            lambda: generate_study_artifact(
                settings=settings,
                chunks=chunks,
                artifact_type=payload.artifact_type,
                language=payload.language,
                temperature=payload.temperature,
                model_name=model,
            )
        )
    return _save(
        db,
        StudyArtifact(video_id=video_id, artifact_type=payload.artifact_type, language=payload.language, content=content, model_name=model),
    )


# --- AI helpers -------------------------------------------------------------------------

# AI generations running at once in this process. Each one waits on Hugging Face for a long time,
# so without a cap a burst would take every worker thread and the whole API would stall.
_ai_slots = threading.BoundedSemaphore(get_settings().ai_max_parallel_requests)


@contextmanager
def _ai_slot() -> Iterator[None]:
    if not _ai_slots.acquire(blocking=False):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The AI is busy with other requests. Try again in a minute.",
            headers={"Retry-After": "30"},
        )
    try:
        yield
    finally:
        _ai_slots.release()


@contextmanager
def _ai_budget(db: Session, settings: Settings, user: User) -> Iterator[None]:
    """Count one AI request against the user's and the server's hourly limits.

    The request is given back when the work fails (transcript unavailable, Hugging Face error), so
    users are only charged for results they get.
    """
    events: list[str] = []
    try:
        if user.role != "admin":
            events.append(
                rate_limit.consume(
                    db,
                    bucket="ai",
                    key=user.id,
                    limit=settings.ai_requests_per_hour,
                    window=timedelta(hours=1),
                    message=f"AI limit reached ({settings.ai_requests_per_hour} requests per hour). Try again later.",
                )
            )
        events.append(
            rate_limit.consume(
                db,
                bucket="ai-global",
                key="all",
                limit=settings.ai_global_requests_per_hour,
                window=timedelta(hours=1),
                message="The AI study tools have reached their hourly limit. Try again later.",
            )
        )
        yield
    except BaseException:
        db.rollback()
        for event_id in events:
            rate_limit.release(db, event_id)
        raise


def _run_ai(call: Callable[[], T]) -> T:
    try:
        return call()
    except LLMNotConfiguredError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except LLMModelNotAllowedError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
    except LLMRequestError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


def _save(db: Session, item: T) -> T:
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


# --- Transcript helpers -----------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _TranscriptOptions:
    chunk_size_seconds: int
    preferred_languages: tuple[str, ...]
    translate_to: str | None

    @classmethod
    def from_payload(cls, payload: _HasTranscriptOptions) -> _TranscriptOptions:
        return cls(payload.chunk_size_seconds, tuple(payload.preferred_languages), payload.translate_to)

    def pick(self, chunks: list[TranscriptChunk]) -> list[TranscriptChunk]:
        """The stored chunks to use: one language, chosen from the request. Empty when none fit."""
        by_language: dict[str, list[TranscriptChunk]] = {}
        for chunk in sorted(chunks, key=lambda item: item.chunk_index):
            by_language.setdefault(chunk.language or "", []).append(chunk)
        if self.translate_to:
            return by_language.get(self.translate_to, [])
        for language in self.preferred_languages:
            if by_language.get(language):
                return by_language[language]
        # Any stored original track is fine; asking YouTube again would return the same one.
        return next(iter(by_language.values()), [])


class _HasTranscriptOptions(Protocol):
    chunk_size_seconds: int
    preferred_languages: list[str]
    translate_to: str | None


def _transcript_for(
    db: Session,
    settings: Settings,
    *,
    video_id: str | None,
    youtube_url: str,
    options: _TranscriptOptions,
) -> tuple[str, list[TranscriptText]]:
    """(video id, transcript chunks in the requested language), fetched from YouTube only when not stored yet.

    Returns plain copies and ends the database transaction, so no connection is held while the
    caller waits on Hugging Face.
    """
    chunks = options.pick(_stored_chunks(db, video_id)) if video_id else []
    if not chunks:
        video_id = _fetch_and_store_transcript(
            db, settings, video_id=video_id, youtube_url=youtube_url, add_video_info=False, chunked=True, options=options
        )
        chunks = options.pick(_stored_chunks(db, video_id))
    if not chunks:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Video has no transcript chunks.")
    texts = snapshot_chunks(chunks)
    db.commit()
    return video_id, texts


def _stored_chunks(db: Session, video_id: str) -> list[TranscriptChunk]:
    return list(db.scalars(select(TranscriptChunk).where(TranscriptChunk.video_id == video_id)).all())


def _fetch_and_store_transcript(
    db: Session,
    settings: Settings,
    *,
    video_id: str | None,
    youtube_url: str,
    add_video_info: bool,
    chunked: bool,
    options: _TranscriptOptions,
) -> str:
    """Download a transcript and store it as one language of the video. Returns the video id.

    Other languages of the same video are kept, so learners asking for different translations do
    not overwrite each other's transcript.
    """
    db.commit()  # no transaction stays open while YouTube answers
    try:
        loaded = load_transcript(
            youtube_url,
            add_video_info=add_video_info,
            chunked=chunked,
            chunk_size_seconds=options.chunk_size_seconds,
            preferred_languages=options.preferred_languages,
            translate_to=options.translate_to,
            proxy_url=settings.youtube_proxy_url,
            timeout_seconds=settings.youtube_timeout_seconds,
        )
    except (InvalidYouTubeUrlError, TranscriptUnavailableError) as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc

    language = loaded.language or ""
    for attempt in range(2):
        try:
            video = _lock_video(db, video_id=video_id, source_url=loaded.source_url) or _create_video(db, loaded)
            video.title = loaded.title or video.title
            video.channel = loaded.channel or video.channel
            video.duration_seconds = loaded.duration_seconds or video.duration_seconds
            video.language = video.language or loaded.language
            video.transcript_status = "loaded"
            db.execute(delete(TranscriptChunk).where(TranscriptChunk.video_id == video.id, TranscriptChunk.language == language))
            for chunk in loaded.chunks:
                db.add(TranscriptChunk(video_id=video.id, language=language, **chunk))
            db.commit()
            return video.id
        except IntegrityError:
            # Another request stored the same video or transcript at the same moment; use theirs.
            db.rollback()
            if attempt:
                raise
    raise AssertionError("unreachable")


def _lock_video(db: Session, *, video_id: str | None, source_url: str) -> Video | None:
    query = select(Video).where(Video.id == video_id) if video_id else select(Video).where(Video.source_url == source_url)
    return db.scalar(query.with_for_update())


def _create_video(db: Session, loaded: LoadedTranscript) -> Video:
    video = Video(source_url=loaded.source_url, language=loaded.language, transcript_status="loaded")
    db.add(video)
    db.flush()
    return video


def _resolve_video(db: Session, *, video_id: str | None, youtube_url: str | None) -> tuple[str | None, str]:
    """(stored video id or None, YouTube URL) for the staff tools."""
    if video_id:
        video = db.get(Video, video_id)
        if not video:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Video not found.")
        return video.id, video.source_url
    if youtube_url:
        url = _normalized_url_or_422(youtube_url)
        return _video_id_for_url(db, url), url
    raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Provide either video_id or youtube_url.")


def _video_id_for_url(db: Session, url: str) -> str | None:
    return db.scalar(select(Video.id).where(Video.source_url == url))


def _normalized_url_or_422(youtube_url: str) -> str:
    try:
        return normalize_youtube_url(youtube_url)
    except InvalidYouTubeUrlError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc


def _require_video_detail(db: Session, video_id: str) -> Video:
    video = db.scalar(
        select(Video)
        .where(Video.id == video_id)
        .options(selectinload(Video.chunks), selectinload(Video.summaries), selectinload(Video.study_artifacts))
    )
    if not video:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Video not found.")
    return video


# --- Query helpers ----------------------------------------------------------------------


def _course_detail_query(course_id: str):
    return (
        select(Course)
        .where(Course.id == course_id)
        .options(
            selectinload(Course.instructor),
            selectinload(Course.sections).selectinload(CourseSection.lessons),
        )
    )


def _lesson_detail_query(lesson_id: str):
    # Transcript chunks are not loaded here: access checks and progress do not need them.
    return (
        select(Lesson)
        .where(Lesson.id == lesson_id)
        .options(selectinload(Lesson.section).selectinload(CourseSection.course).selectinload(Course.sections).selectinload(CourseSection.lessons))
    )


def _latest_summary(
    db: Session, video_id: str, language: str, *, detail_level: str | None = None, model_name: str | None = None
) -> Summary | None:
    query = select(Summary).where(Summary.video_id == video_id, Summary.language == language)
    if detail_level:
        query = query.where(Summary.detail_level == detail_level)
    if model_name:
        query = query.where(Summary.model_name == model_name)
    return db.scalar(query.order_by(Summary.created_at.desc()).limit(1))


def _latest_artifact(db: Session, video_id: str, artifact_type: str, language: str, *, model_name: str | None = None) -> StudyArtifact | None:
    query = select(StudyArtifact).where(
        StudyArtifact.video_id == video_id, StudyArtifact.artifact_type == artifact_type, StudyArtifact.language == language
    )
    if model_name:
        query = query.where(StudyArtifact.model_name == model_name)
    return db.scalar(query.order_by(StudyArtifact.created_at.desc()).limit(1))


def _like_pattern(value: str) -> str:
    escaped = value.strip().replace("/", "//").replace("%", "/%").replace("_", "/_")
    return f"%{escaped}%"


def _client_ip(request: Request) -> str:
    # Behind a reverse proxy this is the real client only when uvicorn trusts the proxy
    # (FORWARDED_ALLOW_IPS); see the README.
    return request.client.host if request.client else "unknown"


def _enrollment_map(db: Session, user_id: str | None) -> dict[str, Enrollment]:
    if not user_id:
        return {}
    enrollments = db.scalars(select(Enrollment).where(Enrollment.user_id == user_id)).all()
    return {enrollment.course_id: enrollment for enrollment in enrollments}


def _find_enrollment(db: Session, *, user_id: str, course_id: str, for_update: bool = False) -> Enrollment | None:
    query = select(Enrollment).where(Enrollment.user_id == user_id, Enrollment.course_id == course_id)
    return db.scalar(query.with_for_update() if for_update else query)


def _manages_course(user: User, course: Course) -> bool:
    return user.role == "admin" or course.instructor_id == user.id


def _can_access_lesson(db: Session, user: User, lesson: Lesson) -> bool:
    course = lesson.section.course
    if lesson.is_preview or _manages_course(user, course):
        return True
    return _find_enrollment(db, user_id=user.id, course_id=course.id) is not None


def _require_lesson_access(db: Session, user: User, lesson_id: str) -> Lesson:
    lesson = db.scalar(_lesson_detail_query(lesson_id))
    if not lesson:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lesson not found.")
    if not _can_access_lesson(db, user, lesson):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Enroll in this course to open this lesson.")
    return lesson


def _course_to_list_read(course: Course, enrollment: Enrollment | None = None) -> CourseListRead:
    lesson_count = sum(len(section.lessons) for section in course.sections)
    return CourseListRead.model_validate(course).model_copy(
        update={
            "section_count": len(course.sections),
            "lesson_count": lesson_count,
            "enrolled": enrollment is not None,
            "progress_percent": enrollment.progress_percent if enrollment else 0,
        }
    )


def _course_to_detail_read(course: Course, enrollment: Enrollment | None, *, full_access: bool) -> CourseDetailRead:
    base = _course_to_list_read(course, enrollment)
    sections = []
    for section in course.sections:
        lessons = []
        for lesson in section.lessons:
            item = LessonRead.model_validate(lesson)
            if not (full_access or lesson.is_preview):
                item = item.model_copy(update={"youtube_url": None, "locked": True})
            lessons.append(item)
        sections.append(SectionRead(id=section.id, title=section.title, position=section.position, lessons=lessons))
    return CourseDetailRead(**base.model_dump(), description=course.description, sections=sections)


def _require_user(db: Session, user_id: str) -> User:
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    return user


def _authorize_user_action(current_user: User, requested_user_id: str) -> None:
    if current_user.role == "admin" or current_user.id == requested_user_id:
        return
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You cannot act on behalf of another user.")


def _calculate_course_progress(db: Session, *, user_id: str, course: Course) -> float:
    lesson_ids = [lesson.id for section in course.sections for lesson in section.lessons]
    if not lesson_ids:
        return 0
    completed_count = db.scalar(
        select(func.count(LessonProgress.id)).where(
            LessonProgress.user_id == user_id,
            LessonProgress.lesson_id.in_(lesson_ids),
            LessonProgress.status == "completed",
        )
    )
    return round((completed_count or 0) / len(lesson_ids) * 100, 2)
