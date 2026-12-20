# Database

The schema is managed with Alembic (`migrations/`). The backend applies pending migrations on startup (`DB_AUTO_MIGRATE=true`), or you can run them yourself from `scholartube-huggingface-be`:

```bash
alembic upgrade head          # uses DATABASE_URL / DB_* / SQLITE_PATH from .env
python -m scripts.init_db     # same thing through the app
alembic upgrade head --sql    # print the SQL instead of running it
```

A database created before migrations existed (by the old `schema.sql` or `create_all`) is detected and stamped at the first revision automatically, then upgraded.

To change the schema, edit the models in `app/models`, then add a migration:

```bash
alembic revision --autogenerate -m "describe the change"
```

`tests/test_migrations.py` fails when the models and migrations drift apart.

## Demo data

`sample_data.sql` resets the demo tables and inserts fixed sample IDs. Do not run it on data you want to keep.

```bash
alembic upgrade head
psql "$DATABASE_URL" -f database/sample_data.sql
```

Demo accounts (public password, local and demo environments only):

```text
student@scholartube.edu / Demo@12345
admin@scholartube.edu / Demo@12345
minh.tran@scholartube.edu / Demo@12345
mai.le@scholartube.edu / Demo@12345
khoa.pham@scholartube.edu / Demo@12345
```

The backend seeds the same data on startup when the course catalog is empty and `SEED_DEMO_DATA` is on (the default only in `development`, `dev`, `local` and `test`).
