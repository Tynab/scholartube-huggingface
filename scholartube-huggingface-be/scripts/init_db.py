"""Create or upgrade the database schema. Run from scholartube-huggingface-be: `python -m scripts.init_db`."""

from app.db.migrate import upgrade_database
from app.db.session import engine


def main() -> None:
    upgrade_database(engine)
    print("Database schema is up to date.")


if __name__ == "__main__":
    main()
