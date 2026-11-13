"""Módulo 39: schemathesis genera requests a partir de schema.yml y comprueba que la API cumple lo
que promete: ningún 500, solo los status documentados, y el JSON con la forma del schema. Los
tests a mano prueban los casos que se te ocurren; este, los que no (un id negativo, un texto de
mil caracteres, un filtro con un carácter raro)."""

from pathlib import Path

import pytest
import schemathesis
from django.conf import settings
from django.core.signals import request_finished, request_started
from django.db import close_old_connections
from hypothesis import HealthCheck
from hypothesis import settings as hypothesis_settings
from rest_framework_simplejwt.tokens import RefreshToken
from schemathesis.checks import negative_data_rejection, positive_data_acceptance

from config.wsgi import application

ESQUEMA = schemathesis.openapi.from_path(Path(settings.BASE_DIR) / "schema.yml")
ESQUEMA.app = application  # las requests van a la app WSGI, sin servidor ni red
# Solo lectura: escribir con datos al azar no deja nada que comprobar y ensucia la BD de cada
# caso. Fuera también lo que no es JSON (el CSV de exportar)
LECTURAS = ESQUEMA.include(method="GET").exclude(path_regex=r"/exportar/$")


# Dos checks dan por hecho que el schema dice todo lo que se valida, y aquí no puede:
# - ?genero=0 cumple el schema (un integer) y es un 400 legítimo: ese género no existe.
# - ?page_size=abc no lo cumple y DRF lo ignora (usa el de por defecto) en vez de dar un 400.
# Los demás (ningún 500, status documentados, JSON con la forma del schema...) siguen activos.
NO_APLICAN = [positive_data_acceptance, negative_data_rejection]


@pytest.fixture
def sin_cerrar_la_conexion():
    """Llamar a la app WSGI directamente dispara request_finished, que cierra la conexión a la BD
    (close_old_connections) y con ella la transacción del test. El Client de Django hace lo mismo
    que aquí: desconectarlo mientras dura la request."""
    request_started.disconnect(close_old_connections)
    request_finished.disconnect(close_old_connections)
    yield
    request_started.connect(close_old_connections)
    request_finished.connect(close_old_connections)


@pytest.fixture
def token(bibliotecario, sin_cerrar_la_conexion):
    return str(RefreshToken.for_user(bibliotecario).access_token)


@pytest.mark.django_db
@LECTURAS.parametrize()
@hypothesis_settings(
    max_examples=25,  # por operación: suficiente para la CI y por debajo del throttle (300/min)
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],  # el token sirve para todos
)
def test_la_api_cumple_su_schema(case, token):
    case.call_and_validate(headers={"Authorization": f"Bearer {token}"}, excluded_checks=NO_APLICAN)
