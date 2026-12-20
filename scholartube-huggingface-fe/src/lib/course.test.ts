import { describe, expect, it } from "vitest";

import { allLessons, defaultLesson, findLesson, pickLesson } from "@/lib/course";
import type { CourseDetailRead, LessonRead } from "@/types/api";

function lesson(id: string, locked = false): LessonRead {
  return {
    id,
    video_id: `video-${id}`,
    title: `Lesson ${id}`,
    description: "",
    position: 1,
    duration_minutes: 5,
    is_preview: !locked,
    youtube_url: locked ? null : `https://www.youtube.com/watch?v=${id}`,
    locked,
  };
}

function course(lessons: LessonRead[][]): CourseDetailRead {
  return {
    id: "course-1",
    title: "Course",
    slug: "course",
    subtitle: "",
    category: "NLP",
    level: "Beginner",
    language: "Vietnamese",
    price: 0,
    rating: 5,
    rating_count: 1,
    students_count: 1,
    duration_minutes: 10,
    thumbnail_url: "",
    instructor: { id: "i", name: "I", role: "instructor", avatar_url: null },
    section_count: lessons.length,
    lesson_count: lessons.flat().length,
    enrolled: false,
    progress_percent: 0,
    description: "",
    sections: lessons.map((items, index) => ({ id: `s${index}`, title: `Section ${index}`, position: index, lessons: items })),
  };
}

describe("course helpers", () => {
  const sample = course([[lesson("a", true)], [lesson("b"), lesson("c", true)]]);

  it("flattens lessons across sections", () => {
    expect(allLessons(sample).map((item) => item.id)).toEqual(["a", "b", "c"]);
    expect(allLessons(null)).toEqual([]);
  });

  it("opens the first unlocked lesson by default", () => {
    expect(defaultLesson(sample)?.id).toBe("b");
    expect(defaultLesson(course([[lesson("x", true)]]))?.id).toBe("x");
    expect(defaultLesson(course([]))).toBeNull();
  });

  it("keeps the requested lesson when it exists", () => {
    expect(findLesson(sample, "c")?.id).toBe("c");
    expect(pickLesson(sample, "c")?.id).toBe("c");
    expect(pickLesson(sample, "missing")?.id).toBe("b");
    expect(pickLesson(sample, null)?.id).toBe("b");
  });
});
