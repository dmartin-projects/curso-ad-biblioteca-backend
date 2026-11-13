# catalogo/exceptions.py (módulo 38)
from django.utils.translation import gettext_lazy as _

from core.exceptions import ErrorDeDominio


class AutorRepetido(ErrorDeDominio):
    """Otra petición creó el mismo autor entre la validación y la INSERT (módulo 33, en bloque)."""

    codigo = "autor_repetido"
    mensaje = _("Alguno de esos autores acaba de darse de alta. Repite la petición.")
