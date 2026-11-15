# core/circuit_breaker.py
from django.core.cache import cache


class CircuitoAbierto(Exception):
    pass


class CircuitBreaker:
    """CLOSED → (umbral fallos seguidos) → OPEN → (enfriamiento) → HALF-OPEN: una sola llamada de prueba.

    El estado vive en la caché (Redis), así que lo comparten todos los procesos.
    """

    def __init__(self, nombre: str, umbral: int = 5, enfriamiento: int = 60, cuenta=(Exception,)):
        self.clave_fallos = f"cb:{nombre}:fallos"
        self.clave_abierto = f"cb:{nombre}:abierto"  # existe mientras está abierto (TTL)
        self.clave_por_probar = f"cb:{nombre}:por_probar"  # se abrió y aún no ha vuelto a cerrar
        self.clave_probando = f"cb:{nombre}:probando"  # la llamada de prueba en curso
        self.umbral, self.enfriamiento = umbral, enfriamiento
        # Qué excepciones dicen "el servicio está mal". Las demás (un 4xx: el dato era malo) significan que el
        # servicio respondió: no abren el circuito y cuentan como una llamada que ha salido bien
        self.cuenta = cuenta

    def llamar(self, funcion, *args, **kwargs):
        if cache.get(self.clave_abierto):
            raise CircuitoAbierto(self.clave_abierto)
        semiabierto = bool(cache.get(self.clave_por_probar))
        # cache.add es atómico: de todas las llamadas que llegan a la vez, solo una prueba
        if semiabierto and not cache.add(self.clave_probando, True, timeout=self.enfriamiento):
            raise CircuitoAbierto(self.clave_probando)
        try:
            resultado = funcion(*args, **kwargs)
        except self.cuenta:
            if semiabierto:
                self._abrir()  # la prueba falla: abierto otra vez, sin esperar a `umbral` fallos
                raise
            cache.add(
                self.clave_fallos, 0, timeout=self.enfriamiento
            )  # crea el contador si no existe
            fallos = cache.incr(self.clave_fallos)  # incremento atómico en Redis
            if fallos >= self.umbral:
                self._abrir()
            raise
        except Exception:
            self._respondio(semiabierto)
            raise
        self._respondio(semiabierto)
        return resultado

    def _respondio(self, semiabierto: bool):
        if semiabierto:  # la prueba ha salido bien: cerrado
            cache.delete_many([self.clave_fallos, self.clave_por_probar, self.clave_probando])
        else:  # una llamada que empezó antes de abrirse no cierra nada: solo pone a cero los fallos
            cache.delete(self.clave_fallos)

    def _abrir(self):
        cache.set(self.clave_abierto, True, timeout=self.enfriamiento)
        cache.set(self.clave_por_probar, True, timeout=None)  # al caducar 'abierto': semiabierto
        cache.delete_many([self.clave_fallos, self.clave_probando])


breaker_ia = CircuitBreaker("ia", umbral=5, enfriamiento=120)
