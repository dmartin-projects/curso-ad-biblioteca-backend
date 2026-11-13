# core/api/metricas_web.py — las Core Web Vitals de los usuarios reales (módulo 57)
"""Lighthouse mide en tu ordenador; esto, en los de los usuarios (RUM, real user monitoring).
Angular manda con navigator.sendBeacon un lote de métricas de web-vitals al ocultarse la pestaña,
y aquí acaban en los logs, una línea por métrica con sus campos: el percentil 75 por ruta sale
de ahí (Loki, o el agregador que uses). Sin SDK de terceros: nada que bloquee la CSP ni un
bloqueador de anuncios."""

import logging

from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

logger = logging.getLogger("frontend.web_vitals")


class MetricaWebSerializer(serializers.Serializer):
    nombre = serializers.ChoiceField(["LCP", "INP", "CLS", "FCP", "TTFB"])
    valor = serializers.FloatField(min_value=0, max_value=600_000)  # ms (CLS: sin unidad)
    valoracion = serializers.ChoiceField(["good", "needs-improvement", "poor"])
    # La ruta con los ids cambiados por :id (lo hace Angular): agrupa y no guarda qué miró quién
    ruta = serializers.RegexField(r"^/[\w\-/:]*$", max_length=200)
    navegacion = serializers.CharField(max_length=30, required=False, allow_blank=True)


class MetricasWeb(APIView):
    # sendBeacon no puede poner Authorization y sí manda cookies: con SessionAuthentication, la
    # cookie de sesión del admin activaría el CSRF y daría 403. No hace falta saber quién es
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_scope = "metricas_web"

    @extend_schema(request=MetricaWebSerializer(many=True), responses={204: None})
    def post(self, request, version):
        entrada = MetricaWebSerializer(
            data=request.data, many=True, allow_empty=False, max_length=10
        )
        entrada.is_valid(raise_exception=True)
        for m in entrada.validated_data:
            logger.info(
                "%s %s en %s: %s",
                m["nombre"],
                m["valoracion"],
                m["ruta"],
                round(m["valor"], 3),
                extra={f"web_vital_{k}": v for k, v in m.items()},  # campos para agregar
            )
        return Response(status=status.HTTP_204_NO_CONTENT)
