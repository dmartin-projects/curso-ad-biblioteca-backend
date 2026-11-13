# core/api/esquema.py
"""Módulo 39: los errores en el schema. drf-spectacular documenta el 200 (o el 201) y nada más,
pero la API también responde 400, 401, 403, 404 y 429, siempre con el mismo formato
(core.api.exceptions). Un cliente generado desde el schema, o schemathesis, solo los conoce si
están escritos. Esta AutoSchema los añade donde pueden salir; si una view ya documenta uno con
@extend_schema (el 401 del login, el 412 de If-Match), manda la view."""

from drf_spectacular.openapi import AutoSchema
from rest_framework.permissions import AllowAny

from core.api.serializers import ProblemaSerializer

ESCRIBEN = {"POST", "PUT", "PATCH"}


class EsquemaConErrores(AutoSchema):
    def _get_response_bodies(self, direction="response"):
        respuestas = super()._get_response_bodies(direction)
        for codigo in self._errores_posibles():
            respuestas.setdefault(codigo, self._get_response_for_code(ProblemaSerializer, codigo))
        return dict(sorted(respuestas.items()))

    def _errores_posibles(self):
        listado = self.method == "GET" and self._is_list_view()
        if self.method in ESCRIBEN or listado:  # datos mal formados o un filtro inválido
            yield "400"
        if not all(isinstance(p, AllowAny) for p in self.view.get_permissions()):
            yield from ("401", "403")
        if "{" in self.path or listado:  # un id que no existe, o una página que no existe
            yield "404"
        if self.view.get_throttles():
            yield "429"
