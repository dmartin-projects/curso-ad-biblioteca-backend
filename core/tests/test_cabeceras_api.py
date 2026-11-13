"""Módulos 36 y 39: las cabeceras RateLimit y Cache-Control de la API."""

import re

import pytest
from rest_framework.test import APIClient

from catalogo.tests.factories import LibroFactory
from usuarios.tests.factories import UsuarioFactory

pytestmark = pytest.mark.django_db
LOGIN = "/api/v1/auth/login/"
MAL = {"email": "nadie@example.com", "password": "x"}


@pytest.fixture
def api():
    cliente = APIClient()
    cliente.force_authenticate(UsuarioFactory())
    return cliente


def restantes(r, politica):
    return int(re.search(rf'"{politica}";r=(\d+)', r["RateLimit"]).group(1))


def test_con_sesion_ve_su_cuota_y_lo_que_le_queda(api):
    r = api.get("/api/v1/libros/")
    assert r["RateLimit-Policy"] == '"user";q=300;w=60'  # el de anónimos no aplica: no sale
    assert re.fullmatch(r'"user";r=299;t=(60|59)', r["RateLimit"])
    assert restantes(api.get("/api/v1/libros/"), "user") == 298


def test_sin_sesion_salen_todos_los_throttles_que_cuentan():
    r = APIClient().post(LOGIN, MAL)
    # UserRateThrottle también cuenta a los anónimos (por IP); login es el throttle_scope
    assert r["RateLimit-Policy"] == '"anon";q=30;w=60, "user";q=300;w=60, "login";q=5;w=60'
    assert restantes(r, "login") == 4


def test_el_429_lleva_ratelimit_a_cero_y_retry_after():
    cliente = APIClient()
    for _ in range(5):
        cliente.post(LOGIN, MAL)
    r = cliente.post(LOGIN, MAL)
    assert r.status_code == 429 and restantes(r, "login") == 0
    t = int(re.search(r'"login";r=0;t=(\d+)', r["RateLimit"]).group(1))
    assert int(r["Retry-After"]) >= t > 0  # Retry-After manda (y no antes del final de la ventana)


def test_sin_autenticar_no_hay_ratelimit():
    r = APIClient().get("/api/v1/libros/")  # 401: los throttles van después de las permissions
    assert r.status_code == 401 and not r.has_header("RateLimit")


def test_cache_control_no_store_sin_etag_y_no_cache_con_etag(api):
    assert api.get("/api/v1/libros/")["Cache-Control"] == "no-store"
    detalle = api.get(f"/api/v1/libros/{LibroFactory().pk}/")
    assert detalle.has_header("ETag")  # módulo 39: el detalle es una conditional request
    assert set(detalle["Cache-Control"].split(", ")) == {"private", "no-cache"}
    assert APIClient().get("/api/v1/libros/")["Cache-Control"] == "no-store"  # también el 401


def test_lo_que_la_view_decide_se_respeta(api):
    r = api.get("/api/v1/generos/")  # cache_page: 15 minutos (módulo 39)
    assert "max-age=900" in r["Cache-Control"]
