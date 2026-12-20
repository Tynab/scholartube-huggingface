import { describe, expect, it } from "vitest";

import { artifactEntries } from "@/lib/artifacts";
import { aiConfigured, compactNumber, formatCurrency, toErrorMessage } from "@/lib/format";
import { transcriptOptions } from "@/lib/transcript";
import type { StudyArtifactRead, SystemStatusRead } from "@/types/api";

function artifact(items: unknown[]): StudyArtifactRead {
  return { id: "a1", video_id: "v1", artifact_type: "flashcards", language: "vi", content: { items }, model_name: "m", created_at: "" };
}

describe("format helpers", () => {
  it("formats numbers and money", () => {
    expect(formatCurrency(19.99)).toBe("$19.99");
    expect(compactNumber(18420)).toBe("18K");
  });

  it("reads error messages", () => {
    expect(toErrorMessage(new Error("boom"))).toBe("boom");
    expect(toErrorMessage("nope")).toBe("Unexpected error");
  });

  it("checks whether Hugging Face is configured", () => {
    expect(aiConfigured({ hf_configured: true } as SystemStatusRead)).toBe(true);
    expect(aiConfigured({ hf_configured: false } as SystemStatusRead)).toBe(false);
    expect(aiConfigured(null)).toBe(false);
  });
});

describe("transcriptOptions", () => {
  it("orders subtitle languages and adds the translation target", () => {
    expect(transcriptOptions("vi-first", "vi")).toEqual({ preferred_languages: ["vi", "en"], translate_to: "vi" });
    expect(transcriptOptions("en-first", "en")).toEqual({ preferred_languages: ["en", "vi"], translate_to: "en" });
  });

  it("leaves translate_to out when subtitles keep their language", () => {
    expect(transcriptOptions("vi-first", "none")).toEqual({ preferred_languages: ["vi", "en"] });
  });
});

describe("artifactEntries", () => {
  it("maps every artifact shape to title and body", () => {
    const entries = artifactEntries(
      artifact([
        { front: "Q1", back: "A1" },
        { term: "Gradient", explanation: "Slope" },
        { question: "2+2?", answer: "4" },
        { title: "Intro", bullets: ["one", "two"] },
        "plain text",
      ]),
    );
    expect(entries).toEqual([
      { title: "Q1", body: "A1" },
      { title: "Gradient", body: "Slope" },
      { title: "2+2?", body: "4" },
      { title: "Intro", body: "one • two" },
      { title: "Item 5", body: "plain text" },
    ]);
  });

  it("limits the list and tolerates missing items", () => {
    expect(artifactEntries(artifact(Array.from({ length: 20 }, (_, index) => ({ front: `Q${index}`, back: "A" }))))).toHaveLength(12);
    expect(artifactEntries({ ...artifact([]), content: {} })).toEqual([]);
  });
});
