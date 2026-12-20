"use client";

import { AlertCircle, CheckCircle2, Database, Loader2, LogOut, UserRound } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { AiPanel, type AiAction } from "@/components/AiPanel";
import { AuthScreen } from "@/components/AuthScreen";
import { CatalogPanel } from "@/components/CatalogPanel";
import { LearningPanel } from "@/components/LearningPanel";
import { StatusPill } from "@/components/ui";
import { useDebouncedValue } from "@/hooks/useDebouncedValue";
import {
  COURSE_PAGE_SIZE,
  createLessonArtifact,
  createLessonSummary,
  enrollCourse,
  getCourse,
  getCourses,
  getLessonStudyState,
  getMe,
  getSystemStatus,
  isCancelled,
  isUnauthorized,
  login as loginRequest,
  logout as logoutRequest,
  register as registerRequest,
  setUnauthorizedHandler,
  updateLessonProgress,
} from "@/lib/api";
import { allLessons, pickLesson } from "@/lib/course";
import { aiConfigured, toErrorMessage } from "@/lib/format";
import {
  readSelectionFromUrl,
  readStoredToken,
  type Selection,
  storeToken,
  TOKEN_STORAGE_KEY,
  writeSelectionToUrl,
} from "@/lib/session";
import { transcriptOptions, type TranscriptPriority, type TranslationTarget } from "@/lib/transcript";
import type {
  AuthLoginPayload,
  AuthRegisterPayload,
  AuthTokenRead,
  CourseDetailRead,
  CourseListRead,
  Language,
  LessonRead,
  StudyArtifactRead,
  SummaryRead,
  SystemStatusRead,
  UserRead,
} from "@/types/api";

type BusyState = "idle" | "auth" | "loading" | "enrolling" | "progress";

const SEARCH_DEBOUNCE_MS = 300;
const SESSION_EXPIRED = "Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.";

export default function Home() {
  const [restoring, setRestoring] = useState(true);
  const [systemStatus, setSystemStatus] = useState<SystemStatusRead | null>(null);
  const [activeUser, setActiveUser] = useState<UserRead | null>(null);
  const [authToken, setAuthToken] = useState<string | null>(null);
  const [courses, setCourses] = useState<CourseListRead[]>([]);
  const [hasMoreCourses, setHasMoreCourses] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [coursesVersion, setCoursesVersion] = useState(0);
  const [selectedCourse, setSelectedCourse] = useState<CourseDetailRead | null>(null);
  const [selectedLesson, setSelectedLesson] = useState<LessonRead | null>(null);
  const [summary, setSummary] = useState<SummaryRead | null>(null);
  const [concepts, setConcepts] = useState<StudyArtifactRead | null>(null);
  const [flashcards, setFlashcards] = useState<StudyArtifactRead | null>(null);
  const [category, setCategory] = useState("all");
  const [query, setQuery] = useState("");
  const [outputLanguage, setOutputLanguage] = useState<Language>("vi");
  const [transcriptPriority, setTranscriptPriority] = useState<TranscriptPriority>("vi-first");
  const [translationTarget, setTranslationTarget] = useState<TranslationTarget>("vi");
  // Navigation and account actions, and AI generation, are tracked apart: an AI call can take
  // minutes, and browsing meanwhile must not mark it as finished.
  const [busy, setBusy] = useState<BusyState>("idle");
  const [aiRunning, setAiRunning] = useState<AiAction | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Course/lesson from the address bar, applied once the user is signed in.
  const pendingSelection = useRef<Selection | null>(null);
  // The lesson on screen right now, read by AI calls when they finish.
  const currentLessonId = useRef<string | null>(null);
  // Increases with every course open, so a slower earlier answer cannot replace a later one.
  const courseRequest = useRef(0);
  const aiAbort = useRef<AbortController | null>(null);

  const debouncedQuery = useDebouncedValue(query, SEARCH_DEBOUNCE_MS);
  const selectedLessonId = selectedLesson?.id ?? null;
  const selectedLessonLocked = selectedLesson?.locked ?? true;

  useEffect(() => {
    currentLessonId.current = selectedLessonId;
  }, [selectedLessonId]);

  const resetSession = useCallback(() => {
    aiAbort.current?.abort();
    storeToken(null);
    setAuthToken(null);
    setActiveUser(null);
    setSystemStatus(null);
    setCourses([]);
    setHasMoreCourses(false);
    setSelectedCourse(null);
    setSelectedLesson(null);
    setSummary(null);
    setConcepts(null);
    setFlashcards(null);
    setCategory("all");
    setQuery("");
    writeSelectionToUrl({ courseId: null, lessonId: null });
  }, []);

  const reportError = useCallback((exception: unknown) => {
    if (isUnauthorized(exception)) {
      // The unauthorized handler has already ended the session.
      setError(SESSION_EXPIRED);
      return;
    }
    if (isCancelled(exception)) return;
    setError(toErrorMessage(exception));
  }, []);

  // Any 401 from the API (expired token, or signed out on another device) ends the session here.
  useEffect(() => {
    setUnauthorizedHandler(() => {
      resetSession();
      setError(SESSION_EXPIRED);
    });
    return () => setUnauthorizedHandler(null);
  }, [resetSession]);

  // Signing in or out in another tab changes the stored token: follow it.
  useEffect(() => {
    function onStorage(event: StorageEvent) {
      if (event.key !== TOKEN_STORAGE_KEY) return;
      if (!event.newValue) {
        resetSession();
      } else if (event.newValue !== authToken) {
        window.location.reload();
      }
    }
    window.addEventListener("storage", onStorage);
    return () => window.removeEventListener("storage", onStorage);
  }, [authToken, resetSession]);

  // Restore a saved session once on mount.
  useEffect(() => {
    let cancelled = false;
    pendingSelection.current = readSelectionFromUrl();
    const storedToken = readStoredToken();

    const restore = storedToken ? getMe(storedToken) : Promise.resolve(null);
    restore
      .then((restoredUser) => {
        if (cancelled || !storedToken || !restoredUser) return;
        setAuthToken(storedToken);
        setActiveUser(restoredUser);
      })
      .catch((exception: unknown) => {
        if (cancelled) return;
        if (isUnauthorized(exception)) {
          storeToken(null);
        } else {
          setError(toErrorMessage(exception));
        }
      })
      .finally(() => {
        if (!cancelled) setRestoring(false);
      });

    return () => {
      cancelled = true;
    };
  }, []);

  // Load the API configuration once signed in.
  useEffect(() => {
    if (!authToken) return;
    let cancelled = false;

    getSystemStatus(authToken)
      .then((status) => {
        if (!cancelled) setSystemStatus(status);
      })
      .catch(() => {
        if (!cancelled) setSystemStatus(null);
      });

    return () => {
      cancelled = true;
    };
  }, [authToken]);

  // Reload the first page of the catalog when the user, filters or enrollment state change.
  useEffect(() => {
    if (!activeUser || !authToken) return;
    let cancelled = false;

    getCourses({ category, query: debouncedQuery.trim() || undefined }, authToken)
      .then((nextCourses) => {
        if (cancelled) return;
        setCourses(nextCourses);
        setHasMoreCourses(nextCourses.length === COURSE_PAGE_SIZE);
      })
      .catch((exception: unknown) => {
        if (!cancelled) reportError(exception);
      });

    return () => {
      cancelled = true;
    };
  }, [activeUser, authToken, category, debouncedQuery, coursesVersion, reportError]);

  // Open the course from the address bar, or the first course of the catalog.
  useEffect(() => {
    if (!activeUser || !authToken || selectedCourse || courses.length === 0) return;
    const pending = pendingSelection.current;
    const firstCourseId = courses[0].id;
    const courseId = pending?.courseId ?? firstCourseId;
    const requestId = ++courseRequest.current;

    getCourse(courseId, authToken)
      .catch((exception: unknown) => (courseId === firstCourseId || isUnauthorized(exception) ? Promise.reject(exception) : getCourse(firstCourseId, authToken)))
      .then((course) => {
        if (requestId !== courseRequest.current) return;
        setSelectedCourse(course);
        setSelectedLesson(pickLesson(course, course.id === pending?.courseId ? pending?.lessonId : null));
        pendingSelection.current = null;
      })
      .catch((exception: unknown) => {
        if (requestId === courseRequest.current) reportError(exception);
      });
  }, [activeUser, authToken, courses, selectedCourse, reportError]);

  // Keep the address bar in sync so a lesson can be shared or reloaded.
  useEffect(() => {
    if (!activeUser) return;
    writeSelectionToUrl({ courseId: selectedCourse?.id ?? null, lessonId: selectedLessonId });
  }, [activeUser, selectedCourse?.id, selectedLessonId]);

  // Load saved AI study material for the lesson being watched, in the chosen language.
  useEffect(() => {
    if (!selectedLessonId || selectedLessonLocked || !authToken) return;
    let cancelled = false;

    getLessonStudyState(selectedLessonId, authToken, outputLanguage)
      .then((state) => {
        if (cancelled) return;
        setSummary(state.summary);
        setConcepts(state.key_concepts);
        setFlashcards(state.flashcards);
      })
      .catch(() => {
        // No saved study material is a normal state; keep the panel empty.
      });

    return () => {
      cancelled = true;
    };
  }, [selectedLessonId, selectedLessonLocked, authToken, outputLanguage]);

  const lessonCount = useMemo(() => allLessons(selectedCourse).length, [selectedCourse]);
  const managedCourseCount = useMemo(
    () => courses.filter((course) => course.instructor.id === activeUser?.id).length,
    [courses, activeUser],
  );

  function clearStudyMaterial() {
    setSummary(null);
    setConcepts(null);
    setFlashcards(null);
  }

  function selectLesson(lesson: LessonRead | null) {
    if (lesson?.id !== selectedLessonId) clearStudyMaterial();
    setSelectedLesson(lesson);
  }

  function changeOutputLanguage(language: Language) {
    clearStudyMaterial();
    setOutputLanguage(language);
  }

  async function runBusy(state: BusyState, action: () => Promise<void>) {
    setError(null);
    setBusy(state);
    try {
      await action();
    } catch (exception) {
      reportError(exception);
    } finally {
      setBusy("idle");
    }
  }

  function startSession(response: AuthTokenRead) {
    storeToken(response.access_token);
    setAuthToken(response.access_token);
    setActiveUser(response.user);
  }

  async function handleLogin(payload: AuthLoginPayload) {
    await runBusy("auth", async () => startSession(await loginRequest(payload)));
  }

  async function handleRegister(payload: AuthRegisterPayload) {
    await runBusy("auth", async () => startSession(await registerRequest(payload)));
  }

  async function handleLogout() {
    const token = authToken;
    resetSession();
    setError(null);
    if (token) {
      // Revoke the token on the server too; signing out locally works even if this fails.
      await logoutRequest(token).catch(() => undefined);
    }
  }

  async function openCourse(courseId: string, keepLessonId?: string | null) {
    if (!authToken) return;
    const requestId = ++courseRequest.current;
    const course = await getCourse(courseId, authToken);
    if (requestId !== courseRequest.current) return; // a later click won
    setSelectedCourse(course);
    selectLesson(pickLesson(course, keepLessonId));
  }

  async function handleLoadMore() {
    if (!authToken) return;
    setLoadingMore(true);
    try {
      const next = await getCourses({ category, query: debouncedQuery.trim() || undefined, offset: courses.length }, authToken);
      setCourses((current) => [...current, ...next.filter((course) => !current.some((item) => item.id === course.id))]);
      setHasMoreCourses(next.length === COURSE_PAGE_SIZE);
    } catch (exception) {
      reportError(exception);
    } finally {
      setLoadingMore(false);
    }
  }

  async function handleEnroll() {
    if (!activeUser || !authToken || !selectedCourse) return;
    const courseId = selectedCourse.id;
    const lessonId = selectedLesson?.id;
    await runBusy("enrolling", async () => {
      await enrollCourse(activeUser.id, courseId, authToken);
      setCoursesVersion((version) => version + 1);
      await openCourse(courseId, lessonId);
    });
  }

  async function handleCompleteLesson() {
    if (!activeUser || !authToken || !selectedCourse || !selectedLesson) return;
    const courseId = selectedCourse.id;
    const lessonId = selectedLesson.id;
    await runBusy("progress", async () => {
      await updateLessonProgress(activeUser.id, lessonId, authToken);
      setCoursesVersion((version) => version + 1);
      await openCourse(courseId, lessonId);
    });
  }

  /** Runs one AI generation and shows the result only if its lesson is still on screen. */
  async function runAi<T>(action: AiAction, call: (lessonId: string, token: string, signal: AbortSignal) => Promise<T>, show: (result: T) => void) {
    if (!selectedLesson || !authToken || aiRunning) return;
    const lessonId = selectedLesson.id;
    const controller = new AbortController();
    aiAbort.current = controller;
    setError(null);
    setAiRunning(action);
    try {
      const result = await call(lessonId, authToken, controller.signal);
      if (currentLessonId.current === lessonId) show(result);
    } catch (exception) {
      reportError(exception);
    } finally {
      if (aiAbort.current === controller) aiAbort.current = null;
      setAiRunning(null);
    }
  }

  function handleSummary() {
    void runAi(
      "summary",
      (lessonId, token, signal) =>
        createLessonSummary(
          lessonId,
          {
            language: outputLanguage,
            detail_level: "standard",
            temperature: 0.2,
            chunk_size_seconds: 120,
            ...transcriptOptions(transcriptPriority, translationTarget),
          },
          token,
          signal,
        ),
      setSummary,
    );
  }

  function handleArtifact(kind: "key_concepts" | "flashcards") {
    void runAi(
      kind === "key_concepts" ? "concepts" : "flashcards",
      (lessonId, token, signal) =>
        createLessonArtifact(
          lessonId,
          {
            artifact_type: kind,
            language: outputLanguage,
            temperature: 0.2,
            chunk_size_seconds: 120,
            ...transcriptOptions(transcriptPriority, translationTarget),
          },
          token,
          signal,
        ),
      kind === "key_concepts" ? setConcepts : setFlashcards,
    );
  }

  if (restoring) {
    return (
      <main className="splash" aria-busy="true">
        <Loader2 className="spin" size={22} />
        <span>Đang tải…</span>
      </main>
    );
  }

  if (!activeUser || !authToken) {
    return <AuthScreen busy={busy === "auth"} error={error} onLogin={handleLogin} onRegister={handleRegister} />;
  }

  const isBusy = busy !== "idle";
  const ready = aiConfigured(systemStatus);
  const managesSelectedCourse = Boolean(selectedCourse && (activeUser.role === "admin" || selectedCourse.instructor.id === activeUser.id));
  const aiDisabledReason = !ready
    ? "Hugging Face chưa được cấu hình (HF_TOKEN), nên chưa tạo được học liệu."
    : selectedLesson?.locked
      ? "Enroll khóa học để dùng AI cho bài này."
      : null;

  return (
    <main className="shell">
      <header className="topbar">
        <div>
          <p className="eyebrow">Marketplace for academic AI learning</p>
          <h1>ScholarTube Edu</h1>
        </div>
        <div className="topbarActions">
          <StatusPill label={systemStatus?.database ?? "offline"} tone={systemStatus ? "ok" : "warn"} icon={<Database size={15} />} />
          <StatusPill
            label={`Hugging Face ${ready ? "ready" : "missing"}`}
            tone={ready ? "ok" : "warn"}
            icon={ready ? <CheckCircle2 size={15} /> : <AlertCircle size={15} />}
          />
          <div className="accountPill">
            <UserRound size={16} />
            <span>
              {activeUser.name} <small>{activeUser.role}</small>
            </span>
            <button type="button" onClick={() => void handleLogout()} title="Logout" aria-label="Logout">
              <LogOut size={16} />
            </button>
          </div>
        </div>
      </header>

      {error ? (
        <div className="notice errorNotice" role="alert">
          <AlertCircle size={18} />
          <span>{error}</span>
        </div>
      ) : null}

      <section className="marketLayout">
        <CatalogPanel
          courses={courses}
          selectedCourseId={selectedCourse?.id ?? null}
          category={category}
          query={query}
          onCategoryChange={setCategory}
          onQueryChange={setQuery}
          onSelectCourse={(courseId) => void runBusy("loading", () => openCourse(courseId))}
          hasMore={hasMoreCourses}
          loadingMore={loadingMore}
          onLoadMore={() => void handleLoadMore()}
        />

        <LearningPanel
          course={selectedCourse}
          lesson={selectedLesson}
          lessonCount={lessonCount}
          canEnroll={!managesSelectedCourse}
          canTrackProgress={Boolean(selectedCourse?.enrolled)}
          enrolling={busy === "enrolling"}
          completing={busy === "progress"}
          disabled={isBusy}
          onEnroll={() => void handleEnroll()}
          onCompleteLesson={() => void handleCompleteLesson()}
          onSelectLesson={selectLesson}
        />

        <AiPanel
          user={activeUser}
          token={authToken}
          systemStatus={systemStatus}
          outputLanguage={outputLanguage}
          onOutputLanguageChange={changeOutputLanguage}
          transcriptPriority={transcriptPriority}
          onTranscriptPriorityChange={setTranscriptPriority}
          translationTarget={translationTarget}
          onTranslationTargetChange={setTranslationTarget}
          summary={summary}
          concepts={concepts}
          flashcards={flashcards}
          running={aiRunning}
          disabled={!selectedLesson || selectedLesson.locked || !ready}
          disabledReason={aiDisabledReason}
          managedCourseCount={managedCourseCount}
          onSummary={handleSummary}
          onArtifact={handleArtifact}
          onCancel={() => aiAbort.current?.abort()}
        />
      </section>
    </main>
  );
}
