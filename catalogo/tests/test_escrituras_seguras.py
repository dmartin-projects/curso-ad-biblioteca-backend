"""Módulo 39, Parte C: escrituras que aguantan reintentos (Idempotency-Key) y ediciones a la vez
(If-Match)."""

from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from catalogo.models import Ejemplar, Genero, Libro
from catalogo.tests.factories import AutorFactory, EjemplarFactory, LibroFactory
from core.models import ClaveIdempotencia
from core.tasks import purgar_claves_idempotencia
from prestamos.models import Prestamo
from usuarios.tests.factories import UsuarioFactory

pytestmark = pytest.mark.django_db
LIBROS = "/api/v1/libros/"


def personal():
    api = APIClient()
    api.usuario = UsuarioFactory(bibliotecario=True)
    api.force_authenticate(api.usuario)
    return api


def alta(isbn="9780441172719", titulo="Dune"):
    return {"titulo": titulo, "isbn": isbn, "autores_ids": [AutorFactory().pk]}


# ── 12. Idempotency-Key ──
def test_reintentar_un_alta_con_la_misma_clave_no_crea_otro_libro():
    api, datos = personal(), alta()
    primera = api.post(LIBROS, datos, headers={"Idempotency-Key": "alta-1"})
    repetida = api.post(LIBROS, datos, headers={"Idempotency-Key": "alta-1"})
    assert primera.status_code == repetida.status_code == 201
    assert repetida.json() == primera.json() and repetida["Idempotent-Replayed"] == "true"
    assert Libro.objects.count() == 1
    # sin la clave, el reintento es un 400 (el ISBN ya existe): el usuario creería que no se guardó
    assert api.post(LIBROS, datos).status_code == 400


def test_la_misma_clave_con_otro_cuerpo_es_422():
    api, datos = personal(), alta()
    assert api.post(LIBROS, datos, headers={"Idempotency-Key": "alta-1"}).status_code == 201
    r = api.post(LIBROS, {**datos, "titulo": "Otro"}, headers={"Idempotency-Key": "alta-1"})
    assert (r.status_code, r.json()["type"]) == (422, "clave_idempotencia_reutilizada")
    assert Libro.objects.count() == 1


def test_la_clave_es_de_cada_usuario():
    ana, luis = personal(), personal()
    assert ana.post(LIBROS, alta(), headers={"Idempotency-Key": "k"}).status_code == 201
    r = luis.post(LIBROS, alta("9780141439518", "Emma"), headers={"Idempotency-Key": "k"})
    # ni choca con la de Ana ni ve su respuesta
    assert r.status_code == 201 and r.json()["titulo"] == "Emma"
    assert Libro.objects.count() == 2


def test_un_error_no_se_guarda_y_el_reintento_vuelve_a_ejecutarse():
    api, datos = personal(), alta()
    r = api.post(LIBROS, {**datos, "autores_ids": []}, headers={"Idempotency-Key": "alta-1"})
    assert r.status_code == 400 and not ClaveIdempotencia.objects.exists()
    assert api.post(LIBROS, datos, headers={"Idempotency-Key": "alta-1"}).status_code == 201


def test_mientras_la_primera_se_ejecuta_la_segunda_es_409(monkeypatch):
    monkeypatch.setattr("core.idempotencia._huella", lambda request: "la-misma")
    api = personal()
    # la primera, aún en curso (completada=False)
    ClaveIdempotencia.objects.create(usuario=api.usuario, clave="alta-1", huella="la-misma")
    r = api.post(LIBROS, alta(), headers={"Idempotency-Key": "alta-1"})
    assert (r.status_code, r.json()["type"]) == (409, "peticion_en_curso")
    assert not Libro.objects.exists()


@pytest.mark.parametrize(
    "hace, completada", [(timedelta(minutes=6), False), (timedelta(hours=25), True)]
)
def test_una_reserva_abandonada_o_caducada_no_bloquea(monkeypatch, hace, completada):
    monkeypatch.setattr("core.idempotencia._huella", lambda request: "la-misma")
    api = personal()
    ClaveIdempotencia.objects.create(
        usuario=api.usuario,
        clave="alta-1",
        huella="la-misma",
        completada=completada,
        status=201,
        cuerpo={"id": 999},
        creada=timezone.now() - hace,
    )
    r = api.post(LIBROS, alta(), headers={"Idempotency-Key": "alta-1"})
    assert r.status_code == 201 and r.json()["id"] != 999 and "Idempotent-Replayed" not in r


def test_clave_no_valida_es_400():
    r = personal().post(LIBROS, alta(), headers={"Idempotency-Key": "x" * 256})
    assert r.status_code == 400 and "Idempotency-Key" in r.json()["errors"]


def test_la_purga_borra_las_de_mas_de_24_horas():
    usuario = UsuarioFactory()
    ClaveIdempotencia.objects.create(
        usuario=usuario, clave="vieja", huella="h", creada=timezone.now() - timedelta(days=2)
    )
    ClaveIdempotencia.objects.create(usuario=usuario, clave="nueva", huella="h")
    assert purgar_claves_idempotencia() == 1
    assert list(ClaveIdempotencia.objects.values_list("clave", flat=True)) == ["nueva"]


def test_prestar_dos_veces_con_la_misma_clave_es_un_solo_prestamo(socio):
    ejemplar = EjemplarFactory()
    api = APIClient()
    api.force_authenticate(socio)
    cuerpo = {"ejemplar_id": ejemplar.pk}
    primera = api.post("/api/v1/prestamos/", cuerpo, headers={"Idempotency-Key": "prestar-1"})
    repetida = api.post("/api/v1/prestamos/", cuerpo, headers={"Idempotency-Key": "prestar-1"})
    assert primera.status_code == repetida.status_code == 201
    assert repetida.json()["id"] == primera.json()["id"] and Prestamo.objects.count() == 1
    # sin la clave, el reintento choca con el préstamo que ya hizo la primera
    assert api.post("/api/v1/prestamos/", cuerpo).json()["type"] == "ejemplar_no_disponible"


# ── 13. If-Match ──
def detalle(libro):
    return f"{LIBROS}{libro.pk}/"


def test_el_detalle_lleva_su_version_como_etag():
    # la factory añade los autores después de crearlo: ya no va por la 1
    libro = LibroFactory()
    assert personal().get(detalle(libro))["ETag"] == f'"{Libro.objects.get(pk=libro.pk).version}"'


def test_modificar_sin_if_match_es_428():
    libro = LibroFactory()
    r = personal().patch(detalle(libro), {"titulo": "Otro"})
    assert (r.status_code, r.json()["type"]) == (428, "falta_if_match")


def test_modificar_la_version_leida_sube_la_etag():
    libro, api = LibroFactory(), personal()
    etag = api.get(detalle(libro))["ETag"]
    r = api.patch(detalle(libro), {"titulo": "Otro"}, headers={"If-Match": etag})
    siguiente = f'"{int(etag.strip(chr(34))) + 1}"'
    assert r.status_code == 200 and r["ETag"] == siguiente  # con ella se puede seguir editando
    assert api.get(detalle(libro))["ETag"] == siguiente


def test_dos_ediciones_desde_la_misma_version_la_segunda_es_412():
    libro, ana, luis = LibroFactory(titulo="Dune"), personal(), personal()
    etag = ana.get(detalle(libro))["ETag"]
    assert luis.get(detalle(libro))["ETag"] == etag  # los dos leen la versión 1
    assert (
        ana.patch(detalle(libro), {"titulo": "Dune (Ana)"}, headers={"If-Match": etag}).status_code
        == 200
    )
    r = luis.patch(detalle(libro), {"titulo": "Dune (Luis)"}, headers={"If-Match": etag})
    assert (r.status_code, r.json()["type"]) == (412, "version_cambiada")
    libro.refresh_from_db()
    assert libro.titulo == "Dune (Ana)"  # el cambio de Ana no se ha pisado


@pytest.mark.parametrize(
    "if_match, esperado", [('W/"1"', 412), ('"otro"', 412), ('"1", "2"', 412), ("*", 200)]
)
def test_if_match_compara_en_modo_fuerte(if_match, esperado):
    libro = LibroFactory()
    Libro.objects.filter(pk=libro.pk).update(version=1)
    assert (
        personal()
        .patch(detalle(libro), {"titulo": "Otro"}, headers={"If-Match": if_match})
        .status_code
        == esperado
    )


def test_la_version_sube_con_todo_lo_que_cambia_el_detalle():
    libro, autor = LibroFactory(), AutorFactory()
    versiones = [Libro.objects.get(pk=libro.pk).version]
    libro.titulo = "Otro"
    libro.save()
    assert libro.version == versiones[-1] + 1  # save() la relee con RETURNING (Django 6.0)
    for cambio in (
        lambda: libro.autores.add(autor),
        lambda: autor.libros.remove(libro),
        lambda: libro.generos.add(Genero.objects.create(nombre="Ensayo breve")),
        lambda: libro.autores.add(autor) or setattr(autor, "nombre", "Otro nombre") or autor.save(),
    ):
        versiones.append(Libro.objects.get(pk=libro.pk).version)
        cambio()
        assert Libro.objects.get(pk=libro.pk).version > versiones[-1]


def test_un_prestamo_no_cambia_la_version():
    """Un préstamo no es una edición del libro: si subiera la versión, el bibliotecario que lo
    edita recibiría un 412 sin que nadie hubiera tocado lo que edita."""
    ejemplar = EjemplarFactory()
    antes = Libro.objects.get(pk=ejemplar.libro_id).version
    Ejemplar.objects.filter(pk=ejemplar.pk).update(estado=Ejemplar.Estado.PRESTADO)
    ejemplar.estado = Ejemplar.Estado.DISPONIBLE
    ejemplar.save()
    assert Libro.objects.get(pk=ejemplar.libro_id).version == antes
