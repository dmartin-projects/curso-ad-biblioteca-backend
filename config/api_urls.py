# config/api_urls.py — todas las API bajo /api/<version>/ (la autenticación va en config/urls.py)
from django.urls import include, path

from core.api.errores_cliente import ErroresDelCliente

urlpatterns = [
    path("", include("catalogo.api.urls")),
    path("", include("prestamos.api.urls")),
    path("", include("notificaciones.api.urls")),  # ticket del WebSocket (módulo 35)
    # módulo 51: lo que Angular no ha capturado (su ErrorHandler)
    path("errores-cliente/", ErroresDelCliente.as_view(), name="errores-cliente"),
]
