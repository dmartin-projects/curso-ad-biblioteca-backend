# config/urls.py
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path, re_path
from django.views.generic import RedirectView
from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularRedocView,
    SpectacularSwaggerView,
)

from core import views as core_views

from . import views

urlpatterns = [
    path("admin/", admin.site.urls),
    # La autenticación no se versiona con los recursos: solo existe en v1, y su cookie de refresh
    # lleva path=/api/v1/auth/ (módulo 35). Con /api/v2/auth/, el navegador no la enviaría
    re_path(r"^api/(?P<version>v1)/auth/", include("usuarios.api.urls")),  # módulo 38
    path("api/<str:version>/", include("config.api_urls")),  # módulo 32
    # módulo 38: esquema OpenAPI y documentación (Swagger UI y Redoc)
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/schema/v2/", SpectacularAPIView.as_view(api_version="v2"), name="schema-v2"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger"),
    path("api/redoc/", SpectacularRedocView.as_view(url_name="schema"), name="redoc"),
    path("health/", views.health, name="health"),
    path("health/live/", core_views.health_live, name="health_live"),
    path("health/ready/", core_views.health_ready, name="health_ready"),
    path("csp-report/", core_views.csp_report, name="csp_report"),
    path("catalogo/", include("catalogo.urls")),
    path("prestamos/", include("prestamos.urls")),
    path("notas/<str:app>/<str:modelo>/<int:pk>/", core_views.notas, name="notas"),
    path("cuentas/", include("django.contrib.auth.urls")),
    path("libros/", RedirectView.as_view(pattern_name="catalogo:lista_libros")),
]

if settings.DEBUG:  # solo en desarrollo y con FileSystemStorage
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

if "silk" in settings.INSTALLED_APPS:  # módulo 30: solo en dev.py
    urlpatterns += [
        path("__debug__/", include("debug_toolbar.urls")),
        path("silk/", include("silk.urls", namespace="silk")),
    ]

admin.site.site_header = "Biblioteca · Administración"
admin.site.site_title = "Biblioteca"
admin.site.index_title = "Panel de gestión"

# módulo 38: /api/no-existe/ también responde con el formato de error de la API
handler404 = "core.views.error_404"
handler500 = "core.views.error_500"
