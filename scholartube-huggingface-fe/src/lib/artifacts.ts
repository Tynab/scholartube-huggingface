import type { StudyArtifactRead } from "@/types/api";

export interface ArtifactEntry {
  title: string;
  body: string;
}

const MAX_ENTRIES = 12;

/** Turn any study artifact (key concepts, flashcards, quiz, outline) into title/body pairs. */
export function artifactEntries(artifact: StudyArtifactRead): ArtifactEntry[] {
  const items = Array.isArray(artifact.content.items) ? artifact.content.items : [];
  return items.slice(0, MAX_ENTRIES).map((item, index) => {
    const record = item && typeof item === "object" ? (item as Record<string, unknown>) : { value: item };
    const title = firstText(record.term, record.front, record.question, record.title) ?? `Item ${index + 1}`;
    const body =
      firstText(record.explanation, record.back, record.why_it_matters, record.answer, record.value) ??
      (Array.isArray(record.bullets) ? record.bullets.map(String).join(" • ") : "");
    return { title, body };
  });
}

function firstText(...values: unknown[]): string | null {
  for (const value of values) {
    if (typeof value === "string" && value.trim()) return value;
    if (typeof value === "number") return String(value);
  }
  return null;
}
