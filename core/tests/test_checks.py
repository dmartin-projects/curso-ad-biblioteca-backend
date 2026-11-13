"""Módulo 29: el check de las views públicas (core/checks.py)."""

from core.checks import vistas_publicas_declaradas


def ids(avisos):
    return [(a.id, a.msg.split(" ")[2 if a.id == "seguridad.W001" else 0]) for a in avisos]


def test_con_la_lista_al_dia_no_avisa():
    assert vistas_publicas_declaradas(None) == []


def test_una_publica_sin_declarar_avisa(settings):
    settings.VISTAS_PUBLICAS = tuple(
        v for v in settings.VISTAS_PUBLICAS if v != "config.views.health"
    )
    assert ids(vistas_publicas_declaradas(None)) == [("seguridad.W001", "config.views.health")]


def test_una_declarada_que_ya_no_es_publica_tambien(settings):
    settings.VISTAS_PUBLICAS = (*settings.VISTAS_PUBLICAS, "core.views.notas")
    assert ids(vistas_publicas_declaradas(None)) == [("seguridad.W002", "core.views.notas")]
