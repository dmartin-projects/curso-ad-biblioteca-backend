# core/bulkhead.py
"""Módulo 27: bulkhead (compartimento estanco). Como los mamparos de un barco: si un servicio externo
se vuelve lento, solo se inunda su compartimento. Cada servicio tiene un número máximo de llamadas en
vuelo por proceso; con todas las plazas ocupadas, la siguiente NO espera (eso es lo que agota los
workers): falla al momento y quien llama hace lo mismo que si el servicio hubiera fallado.

El circuit breaker (§4) deja de llamar a un servicio que FALLA; el bulkhead limita cuánto daño hace uno
que TARDA: con un timeout de 5 s y sin límite, un pico de peticiones deja cientos de llamadas colgadas
a la vez. Para las tareas de Celery, el bulkhead es una cola propia con sus propios workers
(CELERY_TASK_ROUTES)."""

import asyncio
from collections.abc import Awaitable


class CompartimentoLleno(Exception):
    pass


class Compartimento:
    def __init__(self, nombre: str, maximo: int):
        self.nombre = nombre
        self._plazas = asyncio.Semaphore(maximo)

    async def llamar(self, llamada: Awaitable):
        if self._plazas.locked():  # todas ocupadas: fuera, sin hacer cola
            if asyncio.iscoroutine(llamada):
                llamada.close()  # sin esto, Python avisa de una corrutina que nunca se esperó
            raise CompartimentoLleno(self.nombre)
        async with self._plazas:
            return await llamada
