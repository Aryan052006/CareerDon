#!/usr/bin/env bash
set -euo pipefail
python -m pip install -r requirements-staging.txt
python manage.py check --settings=config.settings_staging
python manage.py collectstatic --settings=config.settings_staging --noinput
