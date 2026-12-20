import { CheckCircle2, Clock3, GraduationCap, Layers3, Loader2, Lock, PlayCircle, Star } from "lucide-react";

import { LessonPlayer } from "@/components/LessonPlayer";
import { EmptyState, Metric } from "@/components/ui";
import { compactNumber, formatCurrency } from "@/lib/format";
import type { CourseDetailRead, LessonRead } from "@/types/api";

interface LearningPanelProps {
  course: CourseDetailRead | null;
  lesson: LessonRead | null;
  lessonCount: number;
  canEnroll: boolean;
  canTrackProgress: boolean;
  enrolling: boolean;
  completing: boolean;
  disabled: boolean;
  onEnroll: () => void;
  onCompleteLesson: () => void;
  onSelectLesson: (lesson: LessonRead) => void;
}

export function LearningPanel({
  course,
  lesson,
  lessonCount,
  canEnroll,
  canTrackProgress,
  enrolling,
  completing,
  disabled,
  onEnroll,
  onCompleteLesson,
  onSelectLesson,
}: LearningPanelProps) {
  return (
    <section className="learningPanel">
      <div className="courseHero panel">
        <div className="courseIntro">
          <p className="eyebrow">{course?.category ?? "Course"}</p>
          <h2>{course?.title ?? "Loading courses..."}</h2>
          <p>{course?.description ?? "Đang chuẩn bị dữ liệu khóa học."}</p>
          <div className="heroStats">
            <Metric icon={<Star size={16} />} label="Rating" value={course?.rating ?? "-"} />
            <Metric icon={<GraduationCap size={16} />} label="Students" value={compactNumber(course?.students_count ?? 0)} />
            <Metric icon={<Clock3 size={16} />} label="Duration" value={`${course?.duration_minutes ?? 0}m`} />
            <Metric icon={<Layers3 size={16} />} label="Level" value={course?.level ?? "-"} />
          </div>
        </div>
        <div className="enrollBox">
          <strong>{course ? formatCurrency(course.price) : formatCurrency(0)}</strong>
          <span>{course?.instructor.name}</span>
          <button className="primaryButton" type="button" onClick={onEnroll} disabled={!canEnroll || disabled || course?.enrolled}>
            {enrolling ? <Loader2 className="spin" size={18} /> : <GraduationCap size={18} />}
            {course?.enrolled ? "Enrolled" : canEnroll ? "Enroll" : "Full access"}
          </button>
        </div>
      </div>

      <div className="watchGrid">
        <section className="panel playerPanel">
          <div className="lessonHeader">
            <div>
              <p className="eyebrow">Now watching</p>
              <h2>{lesson?.title ?? "Choose a lesson"}</h2>
            </div>
            <button className="secondaryButton fit" type="button" onClick={onCompleteLesson} disabled={!canTrackProgress || !lesson || lesson.locked || disabled}>
              {completing ? <Loader2 className="spin" size={18} /> : <CheckCircle2 size={18} />}
              Mark complete
            </button>
          </div>
          {lesson?.youtube_url ? (
            <LessonPlayer url={lesson.youtube_url} title={lesson.title} />
          ) : lesson ? (
            <EmptyState title="Bài học đang khóa" description="Enroll khóa học để xem bài này. Các bài preview luôn mở." />
          ) : (
            <EmptyState title="No lesson selected" description="Pick a lesson from the curriculum." />
          )}
        </section>

        <aside className="panel curriculumPanel">
          <div className="panelHeader compact">
            <div>
              <p className="eyebrow">Curriculum</p>
              <h2>{lessonCount} lessons</h2>
            </div>
            {course?.enrolled ? <span className="progressBadge">{course.progress_percent}%</span> : <Lock size={18} />}
          </div>
          <div className="sectionList">
            {course?.sections.map((section) => (
              <div className="sectionBlock" key={section.id}>
                <h3>{section.title}</h3>
                {section.lessons.map((item) => (
                  <button
                    className={`lessonItem ${lesson?.id === item.id ? "active" : ""} ${item.locked ? "locked" : ""}`}
                    type="button"
                    key={item.id}
                    aria-current={lesson?.id === item.id ? "true" : undefined}
                    onClick={() => onSelectLesson(item)}
                  >
                    {item.locked ? <Lock size={17} aria-label="Locked" /> : <PlayCircle size={17} />}
                    <span>{item.title}</span>
                    <small>{item.is_preview && !course?.enrolled ? "Preview" : `${item.duration_minutes}m`}</small>
                  </button>
                ))}
              </div>
            ))}
          </div>
        </aside>
      </div>
    </section>
  );
}
