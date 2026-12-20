"use client";

import { AlertCircle, CheckCircle2, Database, LogOut, UserRound } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";

import { AiPanel, type AiAction } from "@/components/AiPanel";
import { AuthScreen } from "@/components/AuthScreen";
import { CatalogPanel } from "@/components/CatalogPanel";
import { LearningPanel } from "@/components/LearningPanel";
import { StatusPill } from "@/components/ui";
import { useDebouncedValue } from "@/hooks/useDebouncedValue";
import {
  createLessonArtifact,
  createLessonSummary,
  enrollCourse,
  getCourse,
  getCourses,
  getLessonStudyState,
  getMe,
  getSystemStatus,
  isUnauthorized,
  login as loginRequest,
  logout as logoutRequest,
  register as registerRequest,
  updateLessonProgress,
} from "@/lib/api";
import { allLessons, pickLesson } from "@/lib/course";
import { aiConfigured, toErrorMessage } from "@/lib/format";
import { readSelectionFromUrl, readStoredToken, type Selection, storeToken, writeSelectionToUrl } from "@/lib/session";
import { transcriptOptions, type TranscriptPriority, type TranslationTarget } from "@/lib/transcript";
import type {
  AuthLoginPayload,
  AuthRegisterPayload,
  AuthTokenRead,
  CourseDetailRead,
  CourseListRead,
  LessonRead,
  StudyArtifactRead,
  SummaryRead,
  SystemStatusRead,
  UserRead,
} from "@/types/api";

type BusyState = "idle" | "loading" | "auth" | "enrolling" | "progress" | AiAction;

const SEARCH_DEBOUNCE_MS = 300;
const STUDY_LANGUAGE = "vi";

export default function Home() {
  const [systemStatus, setSystemStatus] = useState<SystemStatusRead | null>(null);
  const [activeUser, setActiveUser] = useState<UserRead | null>(null);
  const [authToken, setAuthToken] = useState<string | null>(null);
  const [courses, setCourses] = useState<CourseListRead[]>([]);
  const [coursesVersion, setCoursesVersion] = useState(0);
  const [selectedCourse, setSelectedCourse] = useState<CourseDetailRead | null>(null);
  const [selectedLesson, setSelectedLesson] = useState<LessonRead | null>(null);
  const [summary, setSummary] = useState<SummaryRead | null>(null);
  const [concepts, setConcepts] = useState<StudyArtifactRead | null>(null);
  const [flashcards, setFlashcards] = useState<StudyArtifactRead | null>(null);
  const [category, setCategory] = useState("all");
  const [query, setQuery] = useState("");
  const [transcriptPriority, setTranscriptPriority] = useState<TranscriptPriority>("vi-first");
  const [translationTarget, setTranslationTarget] = useState<TranslationTarget>("vi");
  const [busy, setBusy] = useState<BusyState>("idle");
  const [error, setError] = useState<string | null>(null);

  // Course/lesson from the address bar, applied once the user is signed in.
  const pendingSelection = useRef<Selection | null>(null);
  const debouncedQuery = useDebouncedValue(query, SEARCH_DEBOUNCE_MS);
  const selectedLessonId = selectedLesson?.id ?? null;
  const selectedLessonLocked = selectedLesson?.locked ?? true;

  // Restore a saved session once on mount.
  useEffect(() => {
    let cancelled = false;
    pendingSelection.current = readSelectionFromUrl();

    async function restoreSession() {
      const storedToken = readStoredToken();
      if (!storedToken) return;
      setBusy("loading");
      try {
        const restoredUser = await getMe(storedToken);
        if (!cancelled) {
          setAuthToken(storedToken);
          setActiveUser(restoredUser);
        }
      } catch (exception) {
        if (isUnauthorized(exception)) {
          storeToken(null);
        } else if (!cancelled) {
          setError(toErrorMessage(exception));
        }
      } finally {
        if (!cancelled) setBusy("idle");
      }
    }

    void restoreSession();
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

  // Reload the catalog when the user, filters or enrollment state change.
  useEffect(() => {
    if (!activeUser || !authToken) return;
    let cancelled = false;

    getCourses(activeUser.id, category, debouncedQuery.trim() || undefined, authToken)
      .then((nextCourses) => {
        if (!cancelled) setCourses(nextCourses);
      })
      .catch((exception: unknown) => {
        if (!cancelled) setError(toErrorMessage(exception));
      });

    return () => {
      cancelled = true;
    };
  }, [activeUser, authToken, category, debouncedQuery, coursesVersion]);

  // Open the course from the address bar, or the first course of the catalog.
  useEffect(() => {
    if (!activeUser || !authToken || selectedCourse || courses.length === 0) return;
    const pending = pendingSelection.current;
    const courseId = pending?.courseId ?? courses[0].id;
    let cancelled = false;

    getCourse(courseId, activeUser.id, authToken)
      .catch(() => (courseId === courses[0].id ? Promise.reject(new Error("Course not found.")) : getCourse(courses[0].id, activeUser.id, authToken)))
      .then((course) => {
        if (cancelled) return;
        setSelectedCourse(course);
        setSelectedLesson(pickLesson(course, course.id === pending?.courseId ? pending?.lessonId : null));
        pendingSelection.current = null;
      })
      .catch((exception: unknown) => {
        if (!cancelled) setError(toErrorMessage(exception));
      });

    return () => {
      cancelled = true;
    };
  }, [activeUser, authToken, courses, selectedCourse]);

  // Keep the address bar in sync so a lesson can be shared or reloaded.
  useEffect(() => {
    if (!activeUser) return;
    writeSelectionToUrl({ courseId: selectedCourse?.id ?? null, lessonId: selectedLessonId });
  }, [activeUser, selectedCourse?.id, selectedLessonId]);

  // Load saved AI study material for the lesson being watched.
  useEffect(() => {
    setSummary(null);
    setConcepts(null);
    setFlashcards(null);
    if (!selectedLessonId || selectedLessonLocked || !authToken) return;
    let cancelled = false;

    getLessonStudyState(selectedLessonId, authToken, STUDY_LANGUAGE)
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
  }, [selectedLessonId, selectedLessonLocked, authToken]);

  const lessonCount = useMemo(() => allLessons(selectedCourse).length, [selectedCourse]);
  const managedCourseCount = useMemo(
    () => courses.filter((course) => course.instructor.id === activeUser?.id).length,
    [courses, activeUser],
  );

  function resetSession() {
    storeToken(null);
    setAuthToken(null);
    setActiveUser(null);
    setSystemStatus(null);
    setCourses([]);
    setSelectedCourse(null);
    setSelectedLesson(null);
    setSummary(null);
    setConcepts(null);
    setFlashcards(null);
    setCategory("all");
    setQuery("");
    writeSelectionToUrl({ courseId: null, lessonId: null });
  }

  function reportError(exception: unknown) {
    if (isUnauthorized(exception)) {
      resetSession();
      setError("Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.");
      return;
    }
    setError(toErrorMessage(exception));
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
    if (!activeUser || !authToken) return;
    const course = await getCourse(courseId, activeUser.id, authToken);
    setSelectedCourse(course);
    setSelectedLesson(pickLesson(course, keepLessonId));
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

  async function handleSummary() {
    if (!selectedLesson || !authToken) return;
    const lessonId = selectedLesson.id;
    await runBusy("summary", async () => {
      const result = await createLessonSummary(
        lessonId,
        {
          language: STUDY_LANGUAGE,
          detail_level: "standard",
          temperature: 0.2,
          chunk_size_seconds: 120,
          ...transcriptOptions(transcriptPriority, translationTarget),
        },
        authToken,
      );
      setSummary(result);
    });
  }

  async function handleArtifact(kind: "key_concepts" | "flashcards") {
    if (!selectedLesson || !authToken) return;
    const lessonId = selectedLesson.id;
    await runBusy(kind === "key_concepts" ? "concepts" : "flashcards", async () => {
      const result = await createLessonArtifact(
        lessonId,
        {
          artifact_type: kind,
          language: STUDY_LANGUAGE,
          temperature: 0.2,
          chunk_size_seconds: 120,
          ...transcriptOptions(transcriptPriority, translationTarget),
        },
        authToken,
      );
      if (kind === "key_concepts") {
        setConcepts(result);
      } else {
        setFlashcards(result);
      }
    });
  }

  if (!activeUser) {
    return <AuthScreen busy={busy === "auth" || busy === "loading"} error={error} onLogin={handleLogin} onRegister={handleRegister} />;
  }

  const isBusy = busy !== "idle";
  const isStudent = activeUser.role === "student";
  const ready = aiConfigured(systemStatus);
  const aiRunning: AiAction | null = busy === "summary" || busy === "concepts" || busy === "flashcards" ? busy : null;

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
        />

        <LearningPanel
          course={selectedCourse}
          lesson={selectedLesson}
          lessonCount={lessonCount}
          canEnroll={isStudent}
          canTrackProgress={isStudent && Boolean(selectedCourse?.enrolled)}
          enrolling={busy === "enrolling"}
          completing={busy === "progress"}
          disabled={isBusy}
          onEnroll={() => void handleEnroll()}
          onCompleteLesson={() => void handleCompleteLesson()}
          onSelectLesson={setSelectedLesson}
        />

        <AiPanel
          user={activeUser}
          systemStatus={systemStatus}
          transcriptPriority={transcriptPriority}
          onTranscriptPriorityChange={setTranscriptPriority}
          translationTarget={translationTarget}
          onTranslationTargetChange={setTranslationTarget}
          summary={summary}
          concepts={concepts}
          flashcards={flashcards}
          running={aiRunning}
          disabled={!selectedLesson || selectedLesson.locked || isBusy}
          managedCourseCount={managedCourseCount}
          onSummary={() => void handleSummary()}
          onArtifact={(kind) => void handleArtifact(kind)}
        />
      </section>
    </main>
  );
}
