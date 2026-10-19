"""Módulo 38: versionado del contrato. v2 de libros, autenticación solo en v1 y versiones
deprecadas (Deprecation, Sunset, Link y, al retirarla, 410)."""

import logging
from datetime import UTC, datetime, timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from catalogo.models import Libro
from catalogo.tests.factories import AutorFactory, LibroFactory
from usuarios.tests.factories import UsuarioFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def api(socio):
    cliente = APIClient()
    cliente.force_authenticate(socio)
    return cliente


@pytest.fixture
def personal():
    cliente = APIClient()
    cliente.force_authenticate(UsuarioFactory(bibliotecario=True))
    return cliente


def test_v1_y_v2_del_mismo_libro(api):
    libro = LibroFactory(publicado="1965-08-01")
    v1 = api.get(f"/api/v1/libros/{libro.pk}/").json()
    v2 = api.get(f"/api/v2/libros/{libro.pk}/").json()
    assert v1["publicado"] == v2["fecha_publicacion"] == "1965-08-01"
    assert "fecha_publicacion" not in v1 and "publicado" not in v2
    fila = api.get("/api/v2/libros/").json()["results"][0]
    assert fila["fecha_publicacion"] == "1965-08-01" and "publicado" not in fila


def test_escribir_en_v2_con_su_nombre_y_sus_reglas(personal):
    datos = {"titulo": "Dune", "isbn": "9780441172719", "autores_ids": [AutorFactory().pk]}
    r = personal.post("/api/v2/libros/", {**datos, "fecha_publicacion": "2999-01-01"})
    assert r.status_code == 400 and "fecha_publicacion" in r.json()["errors"]
    r = personal.post("/api/v2/libros/", {**datos, "fecha_publicacion": "1965-08-01"})
    assert r.status_code == 201
    assert str(Libro.objects.get(pk=r.json()["id"]).publicado) == "1965-08-01"


def test_una_version_que_no_existe_es_404(api):
    assert api.get("/api/v3/libros/").status_code == 404


def test_la_autenticacion_solo_esta_en_v1(socio):
    datos = {"email": socio.email, "password": "clave-segura-123"}
    assert APIClient().post("/api/v2/auth/login/", datos).status_code == 404
    assert APIClient().post("/api/v1/auth/login/", datos).status_code == 200


def test_el_esquema_de_v2_tiene_sus_rutas_y_su_campo(api):
    esquema = api.get("/api/schema/v2/?format=json").json()
    assert "/api/v2/libros/" in esquema["paths"] and "/api/v1/libros/" not in esquema["paths"]
    assert "fecha_publicacion" in esquema["components"]["schemas"]["LibroV2"]["properties"]


def plan(deprecada, retirada):
    return {
        "v1": {
            "deprecada": deprecada,
            "retirada": retirada,
            "sucesora": "v2",
            "documentacion": "https://biblioteca.example.com/api/migrar-a-v2",
        }
    }


def test_una_version_deprecada_lo_dice_en_cada_respuesta(api, settings, caplog):
    deprecada = datetime(2026, 1, 1, tzinfo=UTC)
    settings.API_VERSIONES_DEPRECADAS = plan(deprecada, timezone.now() + timedelta(days=30))
    with caplog.at_level(logging.WARNING, logger="api.versiones"):
        r = api.get("/api/v1/libros/")
    assert r.status_code == 200
    assert r["Deprecation"] == f"@{int(deprecada.timestamp())}"
    assert r["Sunset"].endswith(" GMT")  # una fecha HTTP
    assert '</api/v2/>; rel="successor-version"' in r["Link"]
    assert 'rel="deprecation"' in r["Link"]
    assert caplog.records[0].version_api == "v1"  # quién la sigue usando, en los logs
    assert "Deprecation" not in api.get("/api/v2/libros/")  # la sucesora, no


def test_antes_de_la_fecha_de_deprecacion_no_se_avisa(api, settings):
    futuro = timezone.now() + timedelta(days=10)
    settings.API_VERSIONES_DEPRECADAS = plan(futuro, futuro + timedelta(days=180))
    assert "Deprecation" not in api.get("/api/v1/libros/")


def test_una_version_retirada_es_410(api, settings):
    settings.API_VERSIONES_DEPRECADAS = plan(
        datetime(2026, 1, 1, tzinfo=UTC), timezone.now() - timedelta(minutes=1)
    )
    r = api.get("/api/v1/libros/")
    assert (r.status_code, r.json()["type"]) == (410, "version_retirada")
    assert 'rel="successor-version"' in r["Link"]
