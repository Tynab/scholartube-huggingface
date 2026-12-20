import type {
  AuthLoginPayload,
  AuthRegisterPayload,
  AuthTokenRead,
  CourseDetailRead,
  CourseListRead,
  EnrollmentRead,
  HealthRead,
  Language,
  LessonArtifactPayload,
  LessonStudyStateRead,
  LessonSummaryPayload,
  ProgressRead,
  StudyArtifactPayload,
  StudyArtifactRead,
  SummaryPayload,
  SummaryRead,
  SystemStatusRead,
  TranscriptLoadPayload,
  UserRead,
  UserRole,
  VideoDetailRead,
  VideoRead,
} from "@/types/api";

const API_BASE_URL = (process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000/api").replace(/\/+$/, "");

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function request<T>(path: string, init?: RequestInit, token?: string): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...init,
      headers: {
        Accept: "application/json",
        ...(init?.body ? { "Content-Type": "application/json" } : {}),
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
        ...(init?.headers ?? {}),
      },
    });
  } catch {
    throw new ApiError(`Cannot reach the API at ${API_BASE_URL}. Is the backend running?`, 0);
  }

  if (!response.ok) {
    throw new ApiError(await readErrorMessage(response), response.status);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return (await response.json()) as T;
}

async function readErrorMessage(response: Response): Promise<string> {
  const fallback = `${response.status} ${response.statusText}`.trim();
  const raw = await response.text().catch(() => "");
  if (!raw) return fallback;

  try {
    const body = JSON.parse(raw) as { detail?: unknown };
    return formatDetail(body.detail) ?? fallback;
  } catch {
    return raw;
  }
}

/** FastAPI returns `detail` as a string, or as a list of validation errors. */
export function formatDetail(detail: unknown): string | null {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    const messages = detail
      .map((item) => (item && typeof item === "object" && "msg" in item ? String((item as { msg: unknown }).msg) : null))
      .filter((message): message is string => Boolean(message));
    return messages.length ? messages.join("; ") : null;
  }
  return null;
}

export function getHealth(): Promise<HealthRead> {
  return request<HealthRead>("/health", { cache: "no-store" });
}

export function login(payload: AuthLoginPayload): Promise<AuthTokenRead> {
  return request<AuthTokenRead>("/auth/login", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function register(payload: AuthRegisterPayload): Promise<AuthTokenRead> {
  return request<AuthTokenRead>("/auth/register", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function getSystemStatus(token: string): Promise<SystemStatusRead> {
  return request<SystemStatusRead>("/system/status", { cache: "no-store" }, token);
}

/** Signs the user out on every device: all earlier tokens stop working. */
export function logout(token: string): Promise<void> {
  return request<void>("/auth/logout", { method: "POST" }, token);
}

export function getMe(token: string): Promise<UserRead> {
  return request<UserRead>("/auth/me", { cache: "no-store" }, token);
}

export function getVideos(token: string): Promise<VideoRead[]> {
  return request<VideoRead[]>("/videos", { cache: "no-store" }, token);
}

export function getVideo(videoId: string, token: string): Promise<VideoDetailRead> {
  return request<VideoDetailRead>(`/videos/${encodeURIComponent(videoId)}`, { cache: "no-store" }, token);
}

export function loadTranscript(payload: TranscriptLoadPayload, token: string): Promise<VideoDetailRead> {
  return request<VideoDetailRead>("/transcripts", {
    method: "POST",
    body: JSON.stringify(payload),
  }, token);
}

export function createSummary(payload: SummaryPayload, token: string): Promise<SummaryRead> {
  return request<SummaryRead>("/summaries", {
    method: "POST",
    body: JSON.stringify(payload),
  }, token);
}

export function createStudyArtifact(payload: StudyArtifactPayload, token: string): Promise<StudyArtifactRead> {
  return request<StudyArtifactRead>("/study-artifacts", {
    method: "POST",
    body: JSON.stringify(payload),
  }, token);
}

export function listUsers(token: string): Promise<UserRead[]> {
  return request<UserRead[]>("/admin/users", { cache: "no-store" }, token);
}

export function updateUserRole(userId: string, role: UserRole, token: string): Promise<UserRead> {
  return request<UserRead>(`/admin/users/${encodeURIComponent(userId)}/role`, {
    method: "POST",
    body: JSON.stringify({ role }),
  }, token);
}

export function getCourses(userId?: string, category?: string, query?: string, token?: string): Promise<CourseListRead[]> {
  const params = new URLSearchParams();
  if (userId) params.set("user_id", userId);
  if (category && category !== "all") params.set("category", category);
  if (query) params.set("q", query);
  const suffix = params.toString() ? `?${params.toString()}` : "";
  return request<CourseListRead[]>(`/marketplace/courses${suffix}`, { cache: "no-store" }, token);
}

export function getCourse(courseId: string, userId?: string, token?: string): Promise<CourseDetailRead> {
  const suffix = userId ? `?user_id=${encodeURIComponent(userId)}` : "";
  return request<CourseDetailRead>(`/marketplace/courses/${encodeURIComponent(courseId)}${suffix}`, { cache: "no-store" }, token);
}

export function enrollCourse(userId: string, courseId: string, token?: string): Promise<EnrollmentRead> {
  return request<EnrollmentRead>("/marketplace/enrollments", {
    method: "POST",
    body: JSON.stringify({ user_id: userId, course_id: courseId }),
  }, token);
}

export function updateLessonProgress(userId: string, lessonId: string, token?: string): Promise<ProgressRead> {
  return request<ProgressRead>("/marketplace/progress", {
    method: "POST",
    body: JSON.stringify({ user_id: userId, lesson_id: lessonId, progress_percent: 100, completed: true }),
  }, token);
}

export function getLessonStudyState(lessonId: string, token: string, language: Language = "vi"): Promise<LessonStudyStateRead> {
  const query = `?language=${encodeURIComponent(language)}`;
  return request<LessonStudyStateRead>(`/marketplace/lessons/${encodeURIComponent(lessonId)}/study-state${query}`, { cache: "no-store" }, token);
}

export function createLessonSummary(lessonId: string, payload: LessonSummaryPayload, token?: string): Promise<SummaryRead> {
  return request<SummaryRead>(`/marketplace/lessons/${encodeURIComponent(lessonId)}/summary`, {
    method: "POST",
    body: JSON.stringify(payload),
  }, token);
}

export function createLessonArtifact(lessonId: string, payload: LessonArtifactPayload, token?: string): Promise<StudyArtifactRead> {
  return request<StudyArtifactRead>(`/marketplace/lessons/${encodeURIComponent(lessonId)}/artifacts`, {
    method: "POST",
    body: JSON.stringify(payload),
  }, token);
}

export function isUnauthorized(exception: unknown): boolean {
  return exception instanceof ApiError && exception.status === 401;
}
