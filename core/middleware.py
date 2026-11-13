# core/middleware.py
import contextvars
import logging
import re
import time
import uuid
import zoneinfo

from asgiref.sync import iscoroutinefunction, markcoroutinefunction
from django.conf import settings
from django.core.cache import cache
from django.http import JsonResponse
from django.utils import timezone
from django.utils.cache import patch_cache_control
from django.utils.http import http_date
from django.utils.translation import gettext as _

request_id_var = contextvars.ContextVar("request_id", default="-")
ID_VALIDO = re.compile(r"^[A-Za-z0-9-]{1,64}$")
logger = logging.getLogger("rendimiento")


class RequestIdMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        recibido = request.headers.get("X-Request-ID", "")
        # Viene del cliente: solo si tiene forma de id (si no, inyectaría texto en los logs)
        request_id = recibido if ID_VALIDO.match(recibido) else uuid.uuid4().hex
        request.id = request_id
        token = request_id_var.set(request_id)  # accesible desde los logs (módulo 30)
        try:
            response = self.get_response(request)
        finally:
            request_id_var.reset(token)
        response["X-Request-ID"] = request_id
        return response


class TiempoRespuestaMiddleware:
    async_capable = True
    sync_capable = True

    def __init__(self, get_response):
        self.get_response = get_response
        if iscoroutinefunction(self.get_response):
            markcoroutinefunction(self)

    def __call__(self, request):
        if iscoroutinefunction(self):
            return self.__acall__(request)
        inicio = time.perf_counter()
        response = self.get_response(request)
        response["Server-Timing"] = f"app;dur={(time.perf_counter() - inicio) * 1000:.1f}"
        return response

    async def __acall__(self, request):
        inicio = time.perf_counter()
        response = await self.get_response(request)
        response["Server-Timing"] = f"app;dur={(time.perf_counter() - inicio) * 1000:.1f}"
        return response


class MantenimientoMiddleware:
    """Con cache.set("modo_mantenimiento", True), todo responde 503 salvo el admin y la sonda."""

    RUTAS_LIBRES = ("/admin/", "/health/")

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if cache.get("modo_mantenimiento") and not request.path.startswith(self.RUTAS_LIBRES):
            return JsonResponse(
                {"detail": _("En mantenimiento")}, status=503, headers={"Retry-After": "300"}
            )
        return self.get_response(request)


class PeticionesLentasMiddleware:
    UMBRAL_MS = 500

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        inicio = time.perf_counter()
        response = self.get_response(request)
        ms = (time.perf_counter() - inicio) * 1000
        if ms > self.UMBRAL_MS:
            usuario = getattr(request, "user", None)
            logger.warning(
                "Petición lenta %s %s %.0fms usuario=%s id=%s",
                request.method,
                request.path,
                ms,
                usuario.pk if usuario and usuario.is_authenticated else "-",
                getattr(request, "id", "-"),
            )
        return response


# ── módulo 28: la zona horaria del usuario ──
def zona_horaria_middleware(get_response):
    def middleware(request):
        zona = request.headers.get("X-Timezone") or getattr(request.user, "zona_horaria", None)
        try:
            timezone.activate(zoneinfo.ZoneInfo(zona)) if zona else timezone.deactivate()
        except (zoneinfo.ZoneInfoNotFoundError, ValueError):  # ValueError: "../etc" y similares
            timezone.deactivate()
        return get_response(request)

    return middleware


class VersionesDeprecadasMiddleware:
    """Módulo 38: avisa a quien usa una versión de la API que se va a retirar y, pasada la fecha,
    la retira. Las fechas, en settings.API_VERSIONES_DEPRECADAS.

    - Deprecation (RFC 9745): desde cuándo está deprecada, como fecha estructurada (@segundos).
    - Sunset (RFC 8594): cuándo dejará de funcionar.
    - Link: la sucesora (rel="successor-version") y la guía de migración (rel="deprecation").
    - Un aviso en los logs por petición: quién sigue usándola (con su User-Agent), para saber
      cuándo se puede retirar sin romper a nadie.
    """

    VERSION = re.compile(r"^/api/(v\d+)/")
    logger = logging.getLogger("api.versiones")

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        coincide = self.VERSION.match(request.path)
        plan = coincide and settings.API_VERSIONES_DEPRECADAS.get(coincide.group(1))
        if not plan or timezone.now() < plan["deprecada"]:
            return self.get_response(request)
        version = coincide.group(1)
        enlaces = f'</api/{plan["sucesora"]}/>; rel="successor-version"'
        if plan.get("documentacion"):
            enlaces += f', <{plan["documentacion"]}>; rel="deprecation"'
        if timezone.now() >= plan["retirada"]:
            respuesta = JsonResponse(
                {
                    "type": "version_retirada",
                    "title": _("Esta versión de la API ya no existe. Usa %(sucesora)s.")
                    % {"sucesora": plan["sucesora"]},
                    "status": 410,
                    "detail": None,
                    "errors": None,
                    "request_id": request_id_var.get(),
                },
                status=410,
            )
            respuesta["Link"] = enlaces
            return respuesta
        respuesta = self.get_response(request)  # request.user: ya el del JWT (DRF lo asigna)
        respuesta["Deprecation"] = f"@{int(plan['deprecada'].timestamp())}"
        respuesta["Sunset"] = http_date(plan["retirada"].timestamp())
        respuesta["Link"] = enlaces
        self.logger.warning(
            "Petición a la API %s, deprecada: %s %s",
            version,
            request.method,
            request.path,
            extra={
                "version_api": version,
                "usuario_id": getattr(request.user, "pk", None),
                "user_agent": request.headers.get("User-Agent", "")[:200],
            },
        )
        return respuesta


class CabecerasDeLaAPIMiddleware:
    """Módulos 36 y 39: dos cabeceras que toda respuesta de la API debería llevar.

    - RateLimit-Policy y RateLimit: la cuota y lo que queda, de cada throttle que ha contado esta
      petición (core/throttling.py). También en el 429, junto a Retry-After, que manda.
    - Cache-Control: sin él, el navegador (y un proxy, con la cookie de sesión) puede guardar la
      respuesta con sus propias heurísticas. Si la view ya dijo algo (cache_page, SSE), se respeta;
      con ETag, "private, no-cache": guárdala, pero pregunta (If-None-Match → 304); sin ETag,
      "no-store": datos de un usuario que no deben quedarse en el disco de nadie.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if limites := getattr(request, "limites_de_uso", None):
            response["RateLimit-Policy"] = ", ".join(
                f'"{n}";q={q};w={w}' for n, q, w, _r, _t in limites
            )
            response["RateLimit"] = ", ".join(f'"{n}";r={r};t={t}' for n, _q, _w, r, t in limites)
        if request.path.startswith("/api/") and not response.has_header("Cache-Control"):
            if response.has_header("ETag"):
                patch_cache_control(response, private=True, no_cache=True)
            else:
                patch_cache_control(response, no_store=True)
        return response
