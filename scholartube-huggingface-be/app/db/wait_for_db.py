from __future__ import annotations

import time

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.db.session import engine


def main(attempts: int = 30, delay_seconds: float = 2.0) -> None:
    for attempt in range(1, attempts + 1):
        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
            print("Database connection is ready.", flush=True)
            return
        except SQLAlchemyError as exc:
            if attempt == attempts:
                raise SystemExit(f"Database was not ready after {attempts} attempts: {exc}") from exc
            print(f"Waiting for database ({attempt}/{attempts})...", flush=True)
            time.sleep(delay_seconds)


if __name__ == "__main__":
    main()
