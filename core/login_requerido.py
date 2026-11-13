# core/login_requerido.py
"""Módulo 14: login obligatorio por defecto. En su propio archivo, no en core/middleware.py: la configuración del
logging importa aquel antes de que existan las apps, y el middleware de auth de Django las necesita."""

from django.contrib.auth.middleware import LoginRequiredMiddleware
from django.utils.translation import gettext as _

from core.views import _problema_json


class LoginRequeridoMiddleware(LoginRequiredMiddleware):
    """El LoginRequiredMiddleware de Django (5.1+): toda view exige sesión salvo las marcadas con @login_not_required.
    Solo cambia la respuesta sin sesión: el de Django redirige al login (302), que vale para un navegador pero no para
    quien espera JSON (fetch, Angular, curl), que recibiría una página HTML. A esos, 401 con el formato de error de
    siempre. Las views de DRF no pasan por aquí (DRF las marca login_required = False): allí decide
    DEFAULT_PERMISSION_CLASSES."""

    def handle_no_permission(self, request, view_func):
        # Un navegador que navega pide HTML: a él, al formulario de login
        if "text/html" in request.headers.get("Accept", ""):
            return super().handle_no_permission(request, view_func)
        return _problema_json(401, "sin_sesion", _("Inicia sesión para continuar."))
