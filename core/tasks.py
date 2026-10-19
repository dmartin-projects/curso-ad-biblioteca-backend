# core/tasks.py — tareas de mantenimiento de core
from celery import shared_task

from core.idempotencia import purgar_caducadas


@shared_task
def purgar_claves_idempotencia() -> int:
    """Módulo 39: cada noche, las Idempotency-Key de hace más de 24 h (ya no hay reintentos)."""
    return purgar_caducadas()
