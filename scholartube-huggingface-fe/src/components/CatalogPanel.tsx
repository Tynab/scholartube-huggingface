import { BookOpen, Lock, Search, Star } from "lucide-react";

import { ProgressBar } from "@/components/ui";
import { formatCurrency } from "@/lib/format";
import type { CourseListRead } from "@/types/api";

export const COURSE_CATEGORIES = ["all", "Python cơ bản", "Toán học cho AI", "ML/DL", "Computer Vision", "NLP"];

interface CatalogPanelProps {
  courses: CourseListRead[];
  selectedCourseId: string | null;
  category: string;
  query: string;
  onCategoryChange: (category: string) => void;
  onQueryChange: (query: string) => void;
  onSelectCourse: (courseId: string) => void;
}

export function CatalogPanel({ courses, selectedCourseId, category, query, onCategoryChange, onQueryChange, onSelectCourse }: CatalogPanelProps) {
  return (
    <aside className="panel catalogPanel">
      <div className="panelHeader compact">
        <div>
          <p className="eyebrow">Catalog</p>
          <h2>Explore courses</h2>
        </div>
        <BookOpen size={20} />
      </div>

      <label className="searchBox">
        <Search size={17} />
        <input
          value={query}
          onChange={(event) => onQueryChange(event.target.value)}
          placeholder="Search ML, Python, NLP..."
          aria-label="Search courses"
          type="search"
          maxLength={120}
        />
      </label>

      <div className="categoryRow">
        {COURSE_CATEGORIES.map((item) => (
          <button className={`chip ${category === item ? "active" : ""}`} type="button" key={item} aria-pressed={category === item} onClick={() => onCategoryChange(item)}>
            {item === "all" ? "All" : item}
          </button>
        ))}
      </div>

      <div className="courseList">
        {courses.length === 0 ? <p className="mutedCopy">Không có khóa học nào khớp bộ lọc.</p> : null}
        {courses.map((course) => (
          <button
            className={`courseCard ${selectedCourseId === course.id ? "active" : ""}`}
            key={course.id}
            type="button"
            aria-pressed={selectedCourseId === course.id}
            onClick={() => onSelectCourse(course.id)}
          >
            {/* Thumbnails come from arbitrary hosts, so a plain <img> avoids next/image remote config. */}
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={course.thumbnail_url} alt="" loading="lazy" />
            <div>
              <strong>{course.title}</strong>
              <p>{course.subtitle}</p>
              <div className="courseMeta">
                <span>
                  <Star size={13} /> {course.rating}
                </span>
                <span>{formatCurrency(course.price)}</span>
                <span>{course.lesson_count} lessons</span>
                {course.enrolled ? null : <Lock size={13} aria-label="Not enrolled" />}
              </div>
              {course.enrolled ? <ProgressBar value={course.progress_percent} /> : null}
            </div>
          </button>
        ))}
      </div>
    </aside>
  );
}
