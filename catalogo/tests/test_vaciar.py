"""POST /api/v1/libros/vaciar/: el botón "Vaciar catálogo" del frontend (módulo 51)."""

import pytest
from django.contrib.auth.models import Group, Permission
from rest_framework.test import APIClient

from catalogo.models import Libro
from catalogo.tests.factories import LibroFactory
from prestamos.tests.factories import PrestamoFactory
from usuarios.tests.factories import UsuarioFactory

pytestmark = pytest.mark.django_db
URL = "/api/v1/libros/vaciar/"


def cliente(rol: str) -> APIClient:
    api = APIClient()
    if rol == "anonimo":
        return api
    usuario = UsuarioFactory()
    if rol == "bibliotecario":
        usuario.groups.add(Group.objects.get(name="bibliotecarios"))
    if (
        rol == "con_permiso"
    ):  # ningún grupo lo tiene: se asigna a mano desde el admin (o superusuario)
        usuario.user_permissions.add(Permission.objects.get(codename="delete_libro"))
    api.force_authenticate(usuario)
    return api


def test_borra_los_libros_sin_prestamos_y_conserva_los_que_tienen_historial(
    monkeypatch, django_capture_on_commit_callbacks
):
    LibroFactory.create_batch(3)
    prestado = PrestamoFactory().ejemplar.libro
    versiones = []
    monkeypatch.setattr("catalogo.signals.subir_version", versiones.append)

    with django_capture_on_commit_callbacks(execute=True):
        r = cliente("con_permiso").post(URL)

    assert r.status_code == 200
    assert r.json() == {"borrados": 3, "conservados": 1}
    assert list(Libro.objects.all()) == [prestado]
    assert versiones == ["catalogo"]  # una invalidación, no una por libro y ejemplar


@pytest.mark.parametrize(
    ("rol", "esperado"), [("anonimo", 401), ("socio", 403), ("bibliotecario", 403)]
)
def test_solo_quien_tiene_el_permiso_de_borrar_libros(rol, esperado):
    # el bibliotecario escribe en el catálogo, pero borrar libros pide catalogo.delete_libro
    LibroFactory()

    r = cliente(rol).post(URL)

    assert r.status_code == esperado
    assert Libro.objects.count() == 1
