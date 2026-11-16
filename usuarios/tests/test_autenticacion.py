"""Ejercicio del módulo 12."""

import re

import pytest
from django.contrib.auth import authenticate
from django.contrib.auth.hashers import make_password
from django.core import mail
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.http import HttpRequest
from django.test import RequestFactory

from usuarios.models import PerfilSocio, Usuario

pytestmark = pytest.mark.django_db

# django-axes (módulo 29) lleva la cuenta por petición: authenticate() y login() necesitan una
PETICION = RequestFactory().post("/cuentas/login/")


def test_usuario_por_email_y_superusuario():
    u = Usuario.objects.create_user("Ana@Example.COM", password="clave-segura-123", nombre="Ana")
    assert u.email == "ana@example.com"  # el manager lo baja entero, no solo el dominio
    assert u.check_password("clave-segura-123") and not u.is_staff
    admin = Usuario.objects.create_superuser("admin@example.com", "clave-segura-123")
    assert admin.is_staff and admin.is_superuser
    with pytest.raises(ValueError, match="obligatorio"):
        Usuario.objects.create_user("", password="x")


def test_admin_con_perfil_inline(client):
    admin = Usuario.objects.create_superuser("admin@example.com", "clave-segura-123")
    socio = Usuario.objects.create_user("ana@example.com", nombre="Ana")
    PerfilSocio.objects.update_or_create(usuario=socio, defaults={"numero": "S-000001"})
    client.force_login(admin)
    assert client.get("/admin/usuarios/usuario/").status_code == 200
    r = client.get(f"/admin/usuarios/usuario/{socio.pk}/change/")
    assert r.status_code == 200 and b"S-000001" in r.content  # el inline del perfil
    assert client.get("/admin/usuarios/usuario/add/").status_code == 200


def test_entrar_actualiza_el_hash_a_argon2(client, settings):
    settings.PASSWORD_HASHERS = [
        "django.contrib.auth.hashers.Argon2PasswordHasher",
        "django.contrib.auth.hashers.PBKDF2PasswordHasher",
    ]
    u = Usuario.objects.create_user("ana@example.com")
    u.password = make_password("clave-segura-123", hasher="pbkdf2_sha256")  # un usuario "antiguo"
    u.save()
    assert u.password.startswith("pbkdf2_sha256$")
    assert client.login(
        request=HttpRequest(), username="ana@example.com", password="clave-segura-123"
    )
    u.refresh_from_db()
    assert u.password.startswith("argon2$")  # actualizado al entrar


def test_backend_email_o_numero_de_socio():
    u = Usuario.objects.create_user("ana@example.com", password="clave-segura-123")
    PerfilSocio.objects.update_or_create(usuario=u, defaults={"numero": "S-000001"})
    assert (
        authenticate(PETICION, username="ANA@example.com", password="clave-segura-123") == u
    )  # iexact
    assert authenticate(PETICION, username="S-000001", password="clave-segura-123") == u
    assert authenticate(PETICION, username="S-000001", password="mala") is None
    assert authenticate(PETICION, username="nadie@example.com", password="x") is None
    u.is_active = False
    u.save()
    assert authenticate(PETICION, username="ana@example.com", password="clave-segura-123") is None


def test_flujo_de_reseteo_de_contrasena(client):
    Usuario.objects.create_user("ana@example.com", password="vieja-clave-123")
    r = client.post("/cuentas/password_reset/", {"email": "ana@example.com"})
    assert r.status_code == 302 and r["Location"] == "/cuentas/password_reset/done/"
    # un email que no existe recibe exactamente la misma respuesta (y no se envía nada)
    r2 = client.post("/cuentas/password_reset/", {"email": "nadie@example.com"})
    assert r2.status_code == 302 and len(mail.outbox) == 1

    enlace = re.search(r"/cuentas/reset/[^/]+/[^/\s]+/", mail.outbox[0].body).group()
    r = client.get(enlace)  # Django guarda el token en la sesión y redirige a .../set-password/
    assert r.status_code == 302
    r = client.post(
        r["Location"], {"new_password1": "nueva-clave-456", "new_password2": "nueva-clave-456"}
    )
    assert r.status_code == 302 and r["Location"] == "/cuentas/reset/done/"
    assert client.login(
        request=HttpRequest(), username="ana@example.com", password="nueva-clave-456"
    )
    assert client.get(enlace).status_code == 200  # el enlace ya no vale: "enlace no válido"


def test_la_pagina_de_login_tiene_template_y_entra(client):
    # LoginView busca registration/login.html: el admin no la trae (sí las de cambio y reset)
    assert client.get("/cuentas/login/").status_code == 200
    Usuario.objects.create_user(email="ana@ejemplo.es", password="una-clave-larga-1")
    r = client.post(
        "/cuentas/login/", {"username": "ana@ejemplo.es", "password": "una-clave-larga-1"}
    )
    assert r.status_code == 302 and "_auth_user_id" in client.session


def test_el_email_se_guarda_en_minusculas_y_no_se_repite_con_otras():
    """Ana@ y ana@ son el mismo buzón: un solo usuario, se cree por donde se cree."""
    ana = Usuario.objects.create_user("Ana.Ruiz@Ejemplo.COM", "x")
    assert ana.email == "ana.ruiz@ejemplo.com"

    # el admin no pasa por el manager: clean() lo baja y validate_constraints lo detecta
    otra = Usuario(email="ANA.RUIZ@ejemplo.com", nombre="Otra")
    with pytest.raises(ValidationError, match="Ya existe"):
        otra.full_clean(exclude=["password"])
    assert otra.email == "ana.ruiz@ejemplo.com"

    # y aunque alguien se salte todo, la BD no deja crear el duplicado
    with pytest.raises(IntegrityError), transaction.atomic():
        Usuario.objects.create(email="Ana.Ruiz@ejemplo.com")
