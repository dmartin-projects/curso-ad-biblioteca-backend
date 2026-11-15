"""Módulo 33: crear autores en bloque con un ListSerializer (POST /api/v1/autores/en-bloque/)."""

import pytest
from django.contrib.auth.models import Group
from django.db import IntegrityError
from rest_framework.test import APIClient

from catalogo.models import Autor
from catalogo.tests.factories import AutorFactory
from core.cache import obtener_version
from usuarios.tests.factories import UsuarioFactory

pytestmark = pytest.mark.django_db
EN_BLOQUE = "/api/v1/autores/en-bloque/"


@pytest.fixture
def api():
    usuario = UsuarioFactory()
    usuario.groups.add(Group.objects.get(name="bibliotecarios"))
    cliente = APIClient()
    cliente.force_authenticate(usuario)
    return cliente


def test_crea_todos_con_una_insert(api, django_assert_num_queries):
    datos = [
        {"nombre": "Ursula K. Le Guin"},
        {"nombre": "Octavia E. Butler", "nacimiento": "1947-06-22"},
    ]
    # el permiso, los slugs que ya existen y UNA INSERT (más su SAVEPOINT), sean 2 autores o 100
    with django_assert_num_queries(5):
        r = api.post(EN_BLOQUE, datos, format="json")
    assert r.status_code == 201
    assert [a["slug"] for a in r.json()] == ["ursula-k-le-guin", "octavia-e-butler"]
    assert all(a["id"] for a in r.json())  # en PostgreSQL, bulk_create devuelve las pk


def test_todos_o_ninguno_con_el_error_en_su_posicion(api):
    AutorFactory(nombre="Frank Herbert", slug="frank-herbert")
    datos = [{"nombre": "Ana"}, {"nombre": "Frank Herbert"}, {"nombre": ""}, {"nombre": "ana"}]
    r = api.post(EN_BLOQUE, datos, format="json")
    # Primero valida cada autor (AutorSerializer); los repetidos solo se miran si todos están bien
    assert r.status_code == 400 and set(r.json()["errors"]) == {"2.nombre"}
    del datos[2]
    r = api.post(EN_BLOQUE, datos, format="json")
    assert set(r.json()["errors"]) == {"1.nombre", "2.nombre"}  # ya existe / repetido en la lista
    assert not Autor.objects.filter(nombre__iexact="ana").exists()


@pytest.mark.parametrize(
    "datos",
    [[], [{"nombre": f"Autor {i}"} for i in range(101)], {"nombre": "Ana"}],
    ids=["vacia", "mas-de-100", "no-es-una-lista"],
)
def test_una_lista_de_1_a_100(api, datos):
    assert api.post(EN_BLOQUE, datos, format="json").status_code == 400


def test_invalida_la_cache_del_catalogo_una_vez(api, django_capture_on_commit_callbacks):
    antes = obtener_version("catalogo")
    with django_capture_on_commit_callbacks(execute=True):
        api.post(EN_BLOQUE, [{"nombre": "Ana"}, {"nombre": "Luis"}], format="json")
    assert obtener_version("catalogo") == antes + 1  # bulk_create no emite post_save


def test_otra_peticion_a_la_vez_es_un_409(api, monkeypatch):
    def choca(*args, **kwargs):  # la constraint unique del slug, si otra petición se adelanta
        raise IntegrityError("duplicate key value violates unique constraint")

    monkeypatch.setattr(Autor.objects, "bulk_create", choca)
    r = api.post(EN_BLOQUE, [{"nombre": "Ana"}], format="json")
    assert r.status_code == 409 and r.json()["type"] == "autor_repetido"


def test_un_socio_no_puede(api):
    socio = APIClient()
    socio.force_authenticate(UsuarioFactory())
    assert socio.post(EN_BLOQUE, [{"nombre": "Ana"}], format="json").status_code == 403


def test_los_errores_de_la_lista_tienen_la_forma_de_los_de_cada_autor():
    # DRF 3.18 indexa por posición los errores de cada hijo; los de la lista entera, igual
    from catalogo.api.serializers import AutorSerializer

    Autor.objects.create(nombre="Ursula K. Le Guin", slug="ursula-k-le-guin")
    de_cada_autor = AutorSerializer(data=[{"nombre": "Dune"}, {"nombre": ""}], many=True)
    de_la_lista = AutorSerializer(
        data=[{"nombre": "Herbert"}, {"nombre": "Ursula K. Le Guin"}], many=True
    )
    assert not de_cada_autor.is_valid() and not de_la_lista.is_valid()
    assert list(de_cada_autor.errors) == list(de_la_lista.errors) == [1]  # en el JSON, "1"
    assert list(de_la_lista.errors[1]) == ["nombre"]
