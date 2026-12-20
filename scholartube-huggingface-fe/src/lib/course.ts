import type { CourseDetailRead, LessonRead } from "@/types/api";

export function allLessons(course: CourseDetailRead | null): LessonRead[] {
  return course?.sections.flatMap((section) => section.lessons) ?? [];
}

export function findLesson(course: CourseDetailRead, lessonId?: string | null): LessonRead | null {
  if (!lessonId) return null;
  return allLessons(course).find((lesson) => lesson.id === lessonId) ?? null;
}

/** The first lesson the viewer can open, or the first lesson when all are locked. */
export function defaultLesson(course: CourseDetailRead): LessonRead | null {
  const lessons = allLessons(course);
  return lessons.find((lesson) => !lesson.locked) ?? lessons[0] ?? null;
}

/** Keep the requested lesson when it still exists, otherwise fall back to the default one. */
export function pickLesson(course: CourseDetailRead, preferredLessonId?: string | null): LessonRead | null {
  return findLesson(course, preferredLessonId) ?? defaultLesson(course);
}
