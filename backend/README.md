# Backend Skeleton (FastAPI + Celery)

## Setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Run API

```bash
uvicorn app.main:app --reload
```

## Run Worker

```bash
celery -A app.workers.tasks.celery_app worker --loglevel=info
```
