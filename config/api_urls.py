# config/api_urls.py — todas las API bajo /api/<version>/ (la autenticación va en config/urls.py)
from django.urls import include, path

urlpatterns = [
    path("", include("catalogo.api.urls")),
    path("", include("prestamos.api.urls")),
    path("", include("notificaciones.api.urls")),  # ticket del WebSocket (módulo 35)
]
