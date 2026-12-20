import type { Language, TranscriptOptions } from "@/types/api";

export type TranscriptPriority = "vi-first" | "en-first";
export type TranslationTarget = Language | "none";

export const OUTPUT_LANGUAGES: { value: Language; label: string }[] = [
  { value: "vi", label: "Tiếng Việt" },
  { value: "en", label: "English" },
];

export const TRANSCRIPT_PRIORITIES: { value: TranscriptPriority; label: string }[] = [
  { value: "vi-first", label: "Vietnamese → English" },
  { value: "en-first", label: "English → Vietnamese" },
];

export const TRANSLATION_TARGETS: { value: TranslationTarget; label: string }[] = [
  { value: "vi", label: "To Vietnamese" },
  { value: "en", label: "To English" },
  { value: "none", label: "Keep original" },
];

/** Turns the two subtitle choices in the AI panel into the API's transcript options. */
export function transcriptOptions(priority: TranscriptPriority, target: TranslationTarget): TranscriptOptions {
  return {
    preferred_languages: priority === "vi-first" ? ["vi", "en"] : ["en", "vi"],
    ...(target === "none" ? {} : { translate_to: target }),
  };
}
