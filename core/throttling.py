# core/throttling.py
"""Módulo 36: los throttles de DRF, contando además cuánto le queda al cliente. Con eso, el
middleware CabecerasDeLaAPIMiddleware responde con las cabeceras RateLimit-Policy y RateLimit
(borrador del IETF draft-ietf-httpapi-ratelimit-headers): el cliente sabe que se acerca al límite
antes de chocar con el 429, en vez de descubrirlo con él."""

import math

from rest_framework import throttling


class ConCabeceras:
    """Mixin para cualquier SimpleRateThrottle. Apunta la política y lo que queda en la request de
    Django (la de DRF no llega al middleware). Ventana deslizante: `t` es lo que falta para que la
    petición más antigua de la ventana deje de contar, no un reinicio a hora fija."""

    def allow_request(self, request, view):
        permitida = super().allow_request(request, view)
        if getattr(self, "rate", None) is None or getattr(self, "key", None) is None:  # no aplica
            return permitida
        restantes = max(0, self.num_requests - len(self.history))
        hasta = self.history[-1] + self.duration - self.now if self.history else self.duration
        limites = getattr(request._request, "limites_de_uso", [])
        limites.append((self.scope, self.num_requests, self.duration, restantes, math.ceil(hasta)))
        request._request.limites_de_uso = limites
        return permitida


class AnonConCabeceras(ConCabeceras, throttling.AnonRateThrottle):
    pass


class UserConCabeceras(ConCabeceras, throttling.UserRateThrottle):
    pass


class ScopedConCabeceras(ConCabeceras, throttling.ScopedRateThrottle):
    pass
