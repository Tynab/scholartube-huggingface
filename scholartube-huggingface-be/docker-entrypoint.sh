#!/bin/sh
set -eu

python -m app.db.wait_for_db
exec "$@"
