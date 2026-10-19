"""Módulos 29 y 35: el login de la API (JWT) se bloquea igual que el del admin, y responde JSON."""

import pytest
from axes.models import AccessAttempt
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db
LOGIN = "/api/v1/auth/login/"


def test_el_login_de_la_api_tambien_se_bloquea(socio, mocker):
    # el throttle "login" (5/min, módulo 36) cortaría antes: aquí se prueba el bloqueo de la cuenta
    mocker.patch("rest_framework.throttling.ScopedRateThrottle.allow_request", return_value=True)
    api = APIClient()
    for _ in range(4):
        assert api.post(LOGIN, {"email": socio.email, "password": "mal"}).status_code == 401
    assert api.post(LOGIN, {"email": socio.email, "password": "mal"}).status_code == 429
    r = api.post(LOGIN, {"email": socio.email, "password": "clave-segura-123"})
    assert r.status_code == 429 and r["Retry-After"] == "900"
    assert r.json()["type"] == "cuenta_bloqueada" and "Demasiados intentos" in r.json()["title"]


def test_entrar_bien_por_la_api_pone_el_contador_a_cero(socio, mocker):
    mocker.patch("rest_framework.throttling.ScopedRateThrottle.allow_request", return_value=True)
    api = APIClient()
    for _ in range(4):
        api.post(LOGIN, {"email": socio.email, "password": "mal"})
    assert (
        api.post(LOGIN, {"email": socio.email, "password": "clave-segura-123"}).status_code == 200
    )
    assert not AccessAttempt.objects.exists()  # la view avisa con user_logged_in
