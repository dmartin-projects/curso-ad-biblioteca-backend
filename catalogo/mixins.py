from django.http import JsonResponse


class JSONResponseMixin:
    """Sustituye el renderizado de plantillas por JSON."""

    def render_to_response(self, context, **response_kwargs):
        return JsonResponse(self.get_data(context), **response_kwargs)

    def get_data(self, context):
        raise NotImplementedError


class FiltrosLibroMixin:
    """Amplía el queryset de la view (su `model`), no lo sustituye: llama a super() como cualquier mixin."""

    def get_queryset(self):
        qs = super().get_queryset().para_listado().order_by("titulo")
        params = self.request.GET
        if q := params.get("q"):
            qs = qs.buscar(q)
        if autor := params.get("autor"):
            qs = qs.de_autor(autor)
        desde = params.get(
            "desde", ""
        )  # como en lista_libros: solo un año de verdad, o se ignora (nunca un 500)
        if desde.isascii() and desde.isdigit() and 1 <= int(desde) <= 9999:
            qs = qs.filter(publicado__year__gte=int(desde))
        return qs
