# core/logging.py — el id de petición en cada línea de log (módulo 30)
import logging
import re

from .middleware import request_id_var  # lo fija RequestIdMiddleware (módulo 16)


class RequestIdFilter(logging.Filter):
    def filter(self, record):
        record.request_id = request_id_var.get()
        return True


class SinSondasDeSalud(logging.Filter):
    """Módulo 30: fuera de los access logs las peticiones a /health/. Docker o el load balancer las
    hacen cada pocos segundos (miles al día) y entierran las que importan. Se pone en los loggers que
    escriben una línea por petición: runserver (django.server, o django.channels.server con Daphne),
    uvicorn.access y gunicorn.access en producción. Si la sonda falla, su respuesta 503 sí se ve:
    solo se callan las 2xx."""

    SONDA = re.compile(r'"?(?:GET|HEAD) /health/\S* (?:HTTP/[\d.]+"? )?2\d\d\b')

    def filter(self, record):
        return not self.SONDA.search(record.getMessage())
