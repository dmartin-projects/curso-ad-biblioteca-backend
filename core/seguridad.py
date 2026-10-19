# core/seguridad.py — bloqueo por intentos fallidos de login, con django-axes (módulo 29)
from axes.helpers import get_cool_off
from django.conf import settings
from django.http import HttpResponse, JsonResponse
from django.utils.translation import gettext as _

from core.middleware import request_id_var


def usuario_del_intento(request, credentials) -> str | None:
    """El usuario de un intento de login, en minúsculas: "Ana@x.com" y "ana@x.com" entran a la
    misma cuenta (email__iexact) y cuentan como la misma. Llega como username (el admin, el
    formulario de login) o como email (el login de la API, módulo 35)."""
    # sin credentials (la signal user_logged_in), el cuerpo: el de DRF (data) o el del formulario
    datos = credentials or getattr(request, "data", None) or request.POST
    valor = datos.get("username") or datos.get("email")
    return valor.strip().lower() if valor else None


def ip_del_cliente(request) -> str:
    """La IP de quien intenta entrar. Detrás de N proxies (IP_NUM_PROXIES: 1 con Caddy o nginx en
    producción), la que añadió el último proxy en X-Forwarded-For: las anteriores las puede poner
    el propio cliente. Sin esto, todos los intentos vendrían de la IP del proxy."""
    n = settings.IP_NUM_PROXIES
    reenviadas = [ip.strip() for ip in request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")]
    reenviadas = [ip for ip in reenviadas if ip]
    if n and reenviadas:
        return reenviadas[-min(n, len(reenviadas))]
    return request.META.get("REMOTE_ADDR", "")


def respuesta_de_bloqueo(request, original_response=None, credentials=None):
    """Lo que recibe quien ha superado los intentos (429, con Retry-After). En la API, JSON."""
    segundos = int(get_cool_off(request).total_seconds())
    mensaje = _("Demasiados intentos fallidos. Vuelve a intentarlo dentro de %(minutos)d minutos.")
    mensaje %= {"minutos": max(1, segundos // 60)}
    cabeceras = {"Retry-After": str(segundos)}
    if request.path.startswith("/api/"):  # el formato de error de la API (módulo 38)
        cuerpo = {
            "type": "cuenta_bloqueada",
            "title": mensaje,
            "status": 429,
            "detail": None,
            "errors": None,
            "request_id": request_id_var.get(),
        }
        return JsonResponse(cuerpo, status=429, headers=cabeceras)
    return HttpResponse(mensaje, status=429, headers=cabeceras, content_type="text/plain")
