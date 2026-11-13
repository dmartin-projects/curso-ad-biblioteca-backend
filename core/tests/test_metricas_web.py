"""Módulo 57: las Core Web Vitals que manda Angular con sendBeacon acaban en los logs."""

import json
import logging

import pytest
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db
URL = "/api/v1/metricas-web/"
LCP = {
    "nombre": "LCP",
    "valor": 2310.4,
    "valoracion": "good",
    "ruta": "/libros/:id",
    "navegacion": "navigate",
}


def beacon(cliente, cuerpo):
    # Lo que manda navigator.sendBeacon con un Blob de tipo application/json: sin Authorization
    return cliente.post(URL, json.dumps(cuerpo), content_type="application/json")


def test_cada_metrica_es_una_linea_de_log_con_sus_campos(caplog):
    cls = {**LCP, "nombre": "CLS", "valor": 0.31, "valoracion": "poor"}
    with caplog.at_level(logging.INFO, logger="frontend.web_vitals"):
        r = beacon(APIClient(), [LCP, cls])
    assert r.status_code == 204
    lcp, cls_ = caplog.records
    assert lcp.getMessage() == "LCP good en /libros/:id: 2310.4"
    assert cls_.web_vital_valoracion == "poor" and cls_.web_vital_ruta == "/libros/:id"


def test_con_la_cookie_de_sesion_del_admin_no_pide_csrf(django_user_model):
    # sendBeacon manda las cookies: si SessionAuthentication actuara, sin token CSRF sería un 403
    cliente = APIClient(enforce_csrf_checks=True)
    cliente.force_login(django_user_model.objects.create_user(email="admin@example.com"))
    assert beacon(cliente, [LCP]).status_code == 204


@pytest.mark.parametrize(
    "cuerpo",
    [
        [],
        [{**LCP, "nombre": "XYZ"}],
        [{**LCP, "ruta": "/libros/1?email=ana@example.com"}],  # una URL con datos: fuera
        [{**LCP, "valor": -1}],
        [LCP] * 11,
    ],
    ids=["vacio", "metrica-inventada", "ruta-con-query", "negativo", "mas-de-10"],
)
def test_lo_que_no_es_una_metrica_es_un_400(cuerpo):
    assert beacon(APIClient(), cuerpo).status_code == 400
