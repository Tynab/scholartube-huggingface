import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError, formatDetail, getCourses, isUnauthorized, login } from "@/lib/api";

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("formatDetail", () => {
  it("returns string details as they are", () => {
    expect(formatDetail("Invalid email or password.")).toBe("Invalid email or password.");
  });

  it("joins FastAPI validation errors", () => {
    expect(formatDetail([{ msg: "Field required" }, { msg: "Too short" }, { other: 1 }])).toBe("Field required; Too short");
  });

  it("returns null for unknown shapes", () => {
    expect(formatDetail({ nested: true })).toBeNull();
    expect(formatDetail([])).toBeNull();
  });
});

describe("request errors", () => {
  it("raises ApiError with the server message and status", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(401, { detail: "Invalid email or password." })));
    const error = await login({ email: "a@b.io", password: "wrong-pass" }).catch((exception: unknown) => exception);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).message).toBe("Invalid email or password.");
    expect(isUnauthorized(error)).toBe(true);
  });

  it("falls back to the raw body when the error is not JSON", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("Bad gateway", { status: 502, statusText: "Bad Gateway" })));
    await expect(login({ email: "a@b.io", password: "password" })).rejects.toThrow("Bad gateway");
  });

  it("explains when the backend cannot be reached", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("fetch failed")));
    await expect(login({ email: "a@b.io", password: "password" })).rejects.toThrow(/Cannot reach the API/);
  });
});

describe("getCourses", () => {
  it("sends the token and filters, and skips the 'all' category", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(200, []));
    vi.stubGlobal("fetch", fetchMock);
    await getCourses("user-1", "all", "python ml", "token-123");

    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toContain("/marketplace/courses?user_id=user-1&q=python+ml");
    expect(url).not.toContain("category=");
    expect((init.headers as Record<string, string>).Authorization).toBe("Bearer token-123");
    expect((init.headers as Record<string, string>)["Content-Type"]).toBeUndefined();
  });
});
