import datetime as dt

import pytest

from catalogo.models import Autor, Libro

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def datos():
    le_guin = Autor.objects.create(nombre="Ursula K. Le Guin", slug="le-guin")
    herbert = Autor.objects.create(nombre="Frank Herbert", slug="herbert")
    dune = Libro.objects.create(titulo="Dune", isbn="9788497593793", publicado=dt.date(1965, 8, 1))
    dune.autores.add(herbert)
    desposeidos = Libro.objects.create(
        titulo="Los desposeídos", isbn="9788445076187", publicado=dt.date(1974, 5, 1)
    )
    desposeidos.autores.add(le_guin)


def test_lista_cbv_con_los_mismos_filtros(client):
    assert client.get("/catalogo/v2/libros/").json()["count"] == 2
    assert (
        client.get("/catalogo/v2/libros/?desde=1970").json()["results"][0]["titulo"]
        == "Los desposeídos"
    )
    assert client.get("/catalogo/v2/libros/?autor=herbert&q=du").json()["count"] == 1
    assert client.post("/catalogo/v2/libros/").status_code == 405  # BaseListView solo define get


@pytest.mark.parametrize("desde", ["²", "0", "99999", "-5", "abc"])
@pytest.mark.parametrize("ruta", ["/catalogo/libros/", "/catalogo/v2/libros/"])
def test_un_desde_que_no_es_un_anio_se_ignora_sin_500(client, ruta, desde):
    # "²".isdigit() es True y int("²") falla; el año 0 o el 99999 revientan al convertirlo en fecha
    assert client.get(ruta, {"desde": desde}).json()["count"] == 2


def test_autor_cbv(client):
    r = client.get("/catalogo/v2/autores/le-guin/").json()
    assert r["nombre"] == "Ursula K. Le Guin" and r["libros"][0]["titulo"] == "Los desposeídos"
    assert client.get("/catalogo/v2/autores/nadie/").status_code == 404


def test_exportar_csv_filtrado(client):
    r = client.get("/catalogo/v2/libros/exportar/?autor=herbert")
    assert r["Content-Type"] == "text/csv; charset=utf-8"
    filas = r.content.decode().splitlines()
    assert filas == [
        "id,titulo,isbn,autores",
        f"{Libro.objects.get(titulo='Dune').pk},Dune,9788497593793,Frank Herbert",
    ]


def test_el_mixin_de_filtros_amplia_el_queryset_de_la_view_no_lo_sustituye(rf):
    # FiltrosLibroMixin llama a super(): respeta el queryset (o el model) de la view y le añade los filtros
    from django.views.generic.list import BaseListView

    from catalogo.mixins import FiltrosLibroMixin

    class SoloLosSetenta(FiltrosLibroMixin, BaseListView):
        queryset = Libro.objects.filter(publicado__year__gte=1970)

    vista = SoloLosSetenta()
    vista.setup(rf.get("/", {"q": "e"}))  # la "e" está en los dos títulos
    assert [libro.titulo for libro in vista.get_queryset()] == ["Los desposeídos"]
