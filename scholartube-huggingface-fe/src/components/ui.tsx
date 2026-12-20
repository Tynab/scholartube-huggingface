import type { ReactNode } from "react";

export function StatusPill({ label, icon, tone }: { label: string; icon: ReactNode; tone: "ok" | "warn" }) {
  return (
    <span className={`statusPill ${tone}`}>
      {icon}
      {label}
    </span>
  );
}

export function Metric({ icon, label, value }: { icon: ReactNode; label: string; value: string | number }) {
  return (
    <div className="metric">
      {icon}
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}

export function ProgressBar({ value }: { value: number }) {
  const clamped = Math.min(100, Math.max(0, value));
  return (
    <span className="progressTrack" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={clamped} aria-label="Course progress">
      <span style={{ width: `${clamped}%` }} />
    </span>
  );
}

export function EmptyState({ title, description }: { title: string; description: string }) {
  return (
    <div className="emptyState">
      <p>{title}</p>
      <span>{description}</span>
    </div>
  );
}

export function StudyBlock({ title, empty, children }: { title: string; empty: string; children: ReactNode }) {
  return (
    <section className="studyBlock">
      <h3>{title}</h3>
      {children ? children : <p className="mutedCopy">{empty}</p>}
    </section>
  );
}
