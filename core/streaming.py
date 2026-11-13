# core/streaming.py
"""Módulo 30: el contexto de la petición dentro de un StreamingHttpResponse.

El cuerpo de un StreamingHttpResponse no se genera en la view: se genera DESPUÉS, mientras el servidor
lo envía, cuando los middleware ya han vuelto. Para entonces RequestIdMiddleware ha restaurado el
request_id (los logs dirían "-"), y la zona horaria y el idioma activos (asgiref.Local, también
contextvars) pueden ser otros. Este envoltorio guarda una copia del contexto al crear la respuesta y
genera cada trozo dentro de ella."""

import contextvars
from collections.abc import Iterable, Iterator


def con_el_contexto_de_la_peticion(trozos: Iterable) -> Iterator:
    # Una función normal y no un generador: si lo fuera, esta línea no se ejecutaría al llamarla,
    # sino en el primer next(), ya fuera de la view, y copiaría el contexto equivocado
    contexto = contextvars.copy_context()

    def generar():
        iterador = iter(trozos)
        while True:
            try:
                yield contexto.run(next, iterador)
            except StopIteration:
                return

    return generar()
