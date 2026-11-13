# core/checks.py
"""Módulo 29: un check propio del checks framework. Desde el módulo 14 toda view de Django exige
sesión salvo las marcadas con @login_not_required; lo peligroso ya no es olvidar proteger una view,
sino abrir una sin querer. Este check compara las views públicas de verdad con la lista
VISTAS_PUBLICAS de settings: abrir una nueva obliga a declararla (y a justificarla en el
comentario), y la lista no se queda vieja. Corre en cada `manage.py check`, `runserver` y `migrate`;
en la CI, con `--fail-level WARNING`, un aviso para el pipeline."""

import sys
from pathlib import Path

from django.conf import settings
from django.core.checks import Tags, Warning, register
from django.urls import URLPattern, URLResolver, get_resolver


def _vistas(patrones, prefijo=""):
    """Todas las views del URLconf, con su ruta, bajando por los include()."""
    for p in patrones:
        if isinstance(p, URLResolver):
            yield from _vistas(p.url_patterns, prefijo + str(p.pattern))
        elif isinstance(p, URLPattern):
            yield prefijo + str(p.pattern), p.callback


def _nombre(vista) -> str:
    # En una CBV, el nombre de la clase y no el de la función que crea as_view()
    objeto = getattr(vista, "view_class", None) or vista
    return f"{objeto.__module__}.{objeto.__qualname__}"


def _es_nuestra(vista) -> bool:
    """Código del proyecto, no de una dependencia: las de Django (login, admin) o la debug toolbar
    no son cosa nuestra."""
    archivo = Path(getattr(sys.modules.get(vista.__module__), "__file__", None) or "/")
    return archivo.is_relative_to(settings.BASE_DIR) and ".venv" not in archivo.parts


def _es_publica(vista) -> bool:
    # DRF marca todas sus views con login_required = False: allí decide DEFAULT_PERMISSION_CLASSES
    return (
        getattr(vista, "login_required", True) is False
        and not hasattr(vista, "cls")
        and _es_nuestra(vista)
    )


@register(Tags.security, Tags.urls)
def vistas_publicas_declaradas(app_configs, **kwargs):
    declaradas = set(getattr(settings, "VISTAS_PUBLICAS", ()))
    publicas = {}
    for ruta, vista in _vistas(get_resolver().url_patterns):
        if _es_publica(vista):
            publicas.setdefault(_nombre(vista), ruta)
    avisos = [
        Warning(
            f"La view {nombre} (/{ruta}) no exige sesión y no está en VISTAS_PUBLICAS.",
            hint="Si debe ser pública, añádela a VISTAS_PUBLICAS con el motivo; "
            "si no, quita el @login_not_required.",
            id="seguridad.W001",
        )
        for nombre, ruta in sorted(publicas.items())
        if nombre not in declaradas
    ]
    avisos += [
        Warning(
            f"{nombre} está en VISTAS_PUBLICAS pero ya no es una view pública.",
            hint="Quítala de la lista: una lista que no coincide con el código deja de vigilar.",
            id="seguridad.W002",
        )
        for nombre in sorted(declaradas - publicas.keys())
    ]
    return avisos
