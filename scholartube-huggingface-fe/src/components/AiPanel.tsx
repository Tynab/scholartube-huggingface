import { BookOpen, Brain, Loader2, Sparkles } from "lucide-react";

import { StudyBlock } from "@/components/ui";
import { artifactEntries } from "@/lib/artifacts";
import {
  TRANSCRIPT_PRIORITIES,
  TRANSLATION_TARGETS,
  type TranscriptPriority,
  type TranslationTarget,
} from "@/lib/transcript";
import type { StudyArtifactRead, SummaryRead, SystemStatusRead, UserRead } from "@/types/api";

export type AiAction = "summary" | "concepts" | "flashcards";

interface AiPanelProps {
  user: UserRead;
  systemStatus: SystemStatusRead | null;
  transcriptPriority: TranscriptPriority;
  onTranscriptPriorityChange: (priority: TranscriptPriority) => void;
  translationTarget: TranslationTarget;
  onTranslationTargetChange: (target: TranslationTarget) => void;
  summary: SummaryRead | null;
  concepts: StudyArtifactRead | null;
  flashcards: StudyArtifactRead | null;
  running: AiAction | null;
  disabled: boolean;
  managedCourseCount: number;
  onSummary: () => void;
  onArtifact: (kind: "key_concepts" | "flashcards") => void;
}

export function AiPanel({
  user,
  systemStatus,
  transcriptPriority,
  onTranscriptPriorityChange,
  translationTarget,
  onTranslationTargetChange,
  summary,
  concepts,
  flashcards,
  running,
  disabled,
  managedCourseCount,
  onSummary,
  onArtifact,
}: AiPanelProps) {
  return (
    <aside className="panel aiPanel">
      <div className="panelHeader compact">
        <div>
          <p className="eyebrow">AI study</p>
          <h2>Lesson companion</h2>
        </div>
        <Brain size={20} />
      </div>

      <div className="aiActions">
        <button className="secondaryButton" type="button" onClick={onSummary} disabled={disabled}>
          {running === "summary" ? <Loader2 className="spin" size={18} /> : <Sparkles size={18} />}
          Summary
        </button>
        <button className="secondaryButton" type="button" onClick={() => onArtifact("key_concepts")} disabled={disabled}>
          {running === "concepts" ? <Loader2 className="spin" size={18} /> : <Brain size={18} />}
          Concepts
        </button>
        <button className="secondaryButton" type="button" onClick={() => onArtifact("flashcards")} disabled={disabled}>
          {running === "flashcards" ? <Loader2 className="spin" size={18} /> : <BookOpen size={18} />}
          Flashcards
        </button>
      </div>

      <div className="providerBox">
        <span>AI provider</span>
        <strong>Hugging Face</strong>
      </div>
      <label className="providerBox">
        <span>Transcript priority</span>
        <select value={transcriptPriority} onChange={(event) => onTranscriptPriorityChange(event.target.value as TranscriptPriority)}>
          {TRANSCRIPT_PRIORITIES.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
      </label>
      <label className="providerBox">
        <span>Translate subtitles</span>
        <select value={translationTarget} onChange={(event) => onTranslationTargetChange(event.target.value as TranslationTarget)}>
          {TRANSLATION_TARGETS.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
      </label>
      <p className="modelHint">
        Model: {systemStatus?.hf_model ?? "-"} · HF route: {systemStatus?.hf_inference_provider ?? "-"}
      </p>

      <StudyBlock title="Tóm tắt bài học" empty="Nhấn Summary để tạo bản tóm tắt từ transcript.">
        {summary ? <div className="markdownLike">{summary.content}</div> : null}
      </StudyBlock>

      <StudyBlock title="Key concepts" empty="Nhấn Concepts để trích xuất thuật ngữ và ý nghĩa.">
        {concepts ? <ArtifactList artifact={concepts} /> : null}
      </StudyBlock>

      <StudyBlock title="Flashcards" empty="Nhấn Flashcards để tạo thẻ ôn tập.">
        {flashcards ? <ArtifactList artifact={flashcards} /> : null}
      </StudyBlock>

      {user.role !== "student" ? (
        <div className="rolePanel">
          <strong>{user.role === "admin" ? "Admin console" : "Instructor console"}</strong>
          <p>
            {user.role === "admin"
              ? "Admin có thể quản lý người dùng và quyền qua API /api/admin."
              : `Bạn đang phụ trách ${managedCourseCount} course trong catalog.`}
          </p>
        </div>
      ) : null}
    </aside>
  );
}

function ArtifactList({ artifact }: { artifact: StudyArtifactRead }) {
  const entries = artifactEntries(artifact);
  if (!entries.length) {
    return <p className="mutedCopy">Chưa có nội dung hợp lệ.</p>;
  }
  return (
    <div className="artifactList">
      {entries.map((entry, index) => (
        <article className="artifactItem" key={`${artifact.id}-${index}`}>
          <strong>{entry.title}</strong>
          <p>{entry.body}</p>
        </article>
      ))}
    </div>
  );
}
