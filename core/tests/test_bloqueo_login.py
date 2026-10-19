"""Módulo 29: bloqueo por intentos fallidos de login (django-axes), por usuario e IP."""

from datetime import timedelta

import pytest
from axes.models import AccessAttempt
from django.utils import timezone

pytestmark = pytest.mark.django_db
LOGIN = "/admin/login/"


@pytest.fixture
def ana(django_user_model):
    return django_user_model.objects.create_user(
        email="ana@example.com", password="clave-segura-123", is_staff=True
    )


def entrar(client, password, email="ana@example.com", ip="203.0.113.7"):
    datos = {"username": email, "password": password, "next": "/admin/"}
    return client.post(LOGIN, datos, REMOTE_ADDR=ip)


def test_cinco_fallos_bloquean_incluso_con_la_contrasena_buena(client, ana):
    for _ in range(4):
        assert entrar(client, "mal").status_code == 200  # el formulario, con su error
    assert entrar(client, "mal").status_code == 429  # el quinto ya responde el bloqueo
    r = entrar(client, "clave-segura-123")
    assert r.status_code == 429 and int(r["Retry-After"]) == 15 * 60
    assert "Demasiados intentos" in r.content.decode()


def test_el_bloqueo_es_por_usuario_e_ip(client, ana):
    for _ in range(5):
        entrar(client, "mal")
    # desde otra IP, Ana entra: nadie puede bloquear su cuenta desde fuera (denegación de servicio)
    assert entrar(client, "clave-segura-123", ip="198.51.100.4").status_code == 302


def test_mayusculas_y_minusculas_son_la_misma_cuenta(client, ana):
    for email in ("ana@example.com", "ANA@example.com", "Ana@Example.com", "ana@EXAMPLE.com"):
        entrar(client, "mal", email=email)
    entrar(client, "mal", email="AnA@example.com")
    assert entrar(client, "clave-segura-123").status_code == 429


def test_entrar_bien_pone_el_contador_a_cero(client, ana):
    for _ in range(4):
        entrar(client, "mal")
    assert entrar(client, "clave-segura-123").status_code == 302
    assert not AccessAttempt.objects.exists()


def test_pasado_el_bloqueo_se_puede_volver_a_entrar(client, ana):
    for _ in range(5):
        entrar(client, "mal")
    AccessAttempt.objects.update(attempt_time=timezone.now() - timedelta(minutes=16))
    assert entrar(client, "clave-segura-123").status_code == 302


def test_detras_del_proxy_cuenta_la_ip_real(client, ana, settings):
    settings.IP_NUM_PROXIES = 1
    for i in range(5):  # cada uno con una X-Forwarded-For falsa a la izquierda: no le sirve
        client.post(
            LOGIN,
            {"username": "ana@example.com", "password": "mal"},
            REMOTE_ADDR="10.0.0.2",  # el proxy
            HTTP_X_FORWARDED_FOR=f"1.1.1.{i}, 203.0.113.7",
        )
    r = client.post(
        LOGIN,
        {"username": "ana@example.com", "password": "clave-segura-123"},
        REMOTE_ADDR="10.0.0.2",
        HTTP_X_FORWARDED_FOR="203.0.113.7",
    )
    assert r.status_code == 429
