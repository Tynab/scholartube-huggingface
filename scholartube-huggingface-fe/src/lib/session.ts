export const TOKEN_STORAGE_KEY = "scholartube_edu_token";

export function readStoredToken(): string | null {
  try {
    return window.localStorage.getItem(TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function storeToken(token: string | null): void {
  try {
    if (token) {
      window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
    } else {
      window.localStorage.removeItem(TOKEN_STORAGE_KEY);
    }
  } catch {
    // Storage can be unavailable (private mode); the session then lasts for this tab only.
  }
}

/** Course and lesson ids kept in the address bar so that a lesson can be linked and reloaded. */
export interface Selection {
  courseId: string | null;
  lessonId: string | null;
}

export function readSelectionFromUrl(): Selection {
  const params = new URLSearchParams(window.location.search);
  return { courseId: params.get("course"), lessonId: params.get("lesson") };
}

export function writeSelectionToUrl({ courseId, lessonId }: Selection): void {
  const params = new URLSearchParams(window.location.search);
  setOrDelete(params, "course", courseId);
  setOrDelete(params, "lesson", lessonId);
  const query = params.toString();
  const next = `${window.location.pathname}${query ? `?${query}` : ""}${window.location.hash}`;
  if (next !== `${window.location.pathname}${window.location.search}${window.location.hash}`) {
    window.history.replaceState(window.history.state, "", next);
  }
}

function setOrDelete(params: URLSearchParams, key: string, value: string | null): void {
  if (value) {
    params.set(key, value);
  } else {
    params.delete(key);
  }
}
