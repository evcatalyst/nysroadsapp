from celery import Celery

celery_app = Celery(__name__)


@celery_app.task
def create_mail_piece(notice_id: str) -> dict:
    return {"notice_id": notice_id, "status": "queued"}


@celery_app.task
def create_process_job(notice_id: str) -> dict:
    return {"notice_id": notice_id, "status": "queued"}
