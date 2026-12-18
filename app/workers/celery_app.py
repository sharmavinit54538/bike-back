"""
Celery application and beat schedule configuration.
"""
from celery import Celery
from celery.schedules import crontab

from app.core.config import settings

celery_app = Celery(
    "motoparts",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
    include=["app.workers.tasks"],
)

celery_app.conf.update(
    task_serializer=settings.CELERY_TASK_SERIALIZER,
    result_serializer=settings.CELERY_RESULT_SERIALIZER,
    accept_content=settings.CELERY_ACCEPT_CONTENT,
    timezone=settings.CELERY_TIMEZONE,
    enable_utc=settings.CELERY_ENABLE_UTC,
    task_track_started=settings.CELERY_TASK_TRACK_STARTED,
    task_time_limit=settings.CELERY_TASK_TIME_LIMIT,
    worker_prefetch_multiplier=settings.CELERY_WORKER_PREFETCH_MULTIPLIER,
    worker_max_tasks_per_child=settings.CELERY_WORKER_MAX_TASKS_PER_CHILD,
    beat_schedule={
        "release-expired-reservations-every-5m": {
            "task": "app.workers.tasks.release_expired_reservations_task",
            "schedule": 300.0,
        },
        "cleanup-auth-records-hourly": {
            "task": "app.workers.tasks.cleanup_expired_auth_records_task",
            "schedule": 3600.0,
        },
        "low-stock-check-daily-6am": {
            "task": "app.workers.tasks.low_stock_check_task",
            "schedule": crontab(hour=6, minute=0),
        },
        "refresh-materialized-views-daily-1am": {
            "task": "app.workers.tasks.refresh_materialized_views_task",
            "schedule": crontab(hour=1, minute=0),
        },
    },
)
