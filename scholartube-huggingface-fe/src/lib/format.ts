import type { SystemStatusRead } from "@/types/api";

export function toErrorMessage(exception: unknown): string {
  return exception instanceof Error && exception.message ? exception.message : "Unexpected error";
}

/** True when the backend has a Hugging Face token, so the AI study tools can run. */
export function aiConfigured(status: SystemStatusRead | null): boolean {
  return Boolean(status?.hf_configured);
}

export function compactNumber(value: number): string {
  return new Intl.NumberFormat("en", { notation: "compact" }).format(value);
}

export function formatCurrency(value: number): string {
  return new Intl.NumberFormat("en", { style: "currency", currency: "USD" }).format(value);
}
