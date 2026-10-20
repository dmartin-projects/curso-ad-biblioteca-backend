"""Módulo 51: los errores que Angular no ha capturado llegan a los logs (y a Sentry) con su
referencia."""

import logging

import pytest
import sentry_sdk
from rest_framework.test import APIClient

from core.tests.test_observabilidad import TransporteDePrueba

URL = "/api/v1/errores-cliente/"
ERROR = {
    "mensaje": "Cannot read properties of undefined",
    "pila": "TypeError: …\n at x",
    "url": "/",
}


@pytest.fixture
def sentry():
    transporte = TransporteDePrueba()
    sentry_sdk.init(dsn="https://clave@sentry.example/1", transport=transporte)
    yield transporte
    sentry_sdk.init()  # sin DSN: desactivado


def test_llega_a_los_logs_con_la_referencia_del_aviso(db, caplog):
    with caplog.at_level(logging.ERROR, logger="frontend"):
        r = APIClient().post(URL, ERROR, headers={"X-Request-ID": "ref-del-aviso-1"})
    assert r.status_code == 204  # sin sesión también: puede fallar la pantalla de login
    (registro,) = caplog.records
    assert registro.getMessage() == "Error en el navegador: Cannot read properties of undefined"
    assert registro.request_id == "ref-del-aviso-1"  # el filtro de logging del módulo 30
    assert registro.pila.startswith("TypeError") and registro.usuario_id is None


def test_no_puede_inventarse_lineas_de_log(db, caplog):
    falso = {**ERROR, "mensaje": "x\n2026-11-11 INFO django Login correcto de admin"}
    with caplog.at_level(logging.ERROR, logger="frontend"):
        APIClient().post(URL, falso)
    assert "\n" not in caplog.records[0].getMessage()


def test_lo_que_no_cabe_es_400(db):
    r = APIClient().post(URL, {**ERROR, "mensaje": "x" * 501})
    assert r.status_code == 400 and "mensaje" in r.json()["errors"]


def test_llega_a_sentry(db, sentry):
    APIClient().post(URL, ERROR)
    sentry_sdk.flush()
    (evento,) = sentry.eventos
    assert evento["level"] == "error" and evento["logger"] == "frontend"
    assert "Cannot read properties" in evento["logentry"]["message"] % tuple(
        evento["logentry"].get("params") or ()
    )
