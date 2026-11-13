# catalogo/api/views.py
from django.core.cache import cache
from django.db import transaction
from django.db.models import Count, Q
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from catalogo.models import Ejemplar, Libro
from catalogo.signals import una_invalidacion
from core.cache import obtener_version


class EstadisticasSerializer(serializers.Serializer):
    """Solo documenta la respuesta (drf-spectacular no puede deducirla de un aggregate)."""

    libros = serializers.IntegerField()
    con_ejemplares_disponibles = serializers.IntegerField()


def _estadisticas() -> dict:
    return Libro.objects.aggregate(
        libros=Count("id", distinct=True),  # el JOIN con ejemplares repite cada libro
        con_ejemplares_disponibles=Count(
            "id", filter=Q(ejemplares__estado=Ejemplar.Estado.DISPONIBLE), distinct=True
        ),
    )


def estadisticas_cacheadas() -> dict:
    """Módulo 39: caché de bajo nivel con la versión del catálogo (módulo 23). Cualquier cambio en
    libros, autores, autorías o ejemplares sube la versión y la clave antigua deja de usarse."""
    clave = f"catalogo:v{obtener_version('catalogo')}:estadisticas"
    return cache.get_or_set(clave, _estadisticas, timeout=60 * 60)


@extend_schema(responses=EstadisticasSerializer)
@api_view(["GET"])
@permission_classes([AllowAny])  # pública: lo declara explícitamente
def estadisticas_catalogo(request, version):
    return Response(estadisticas_cacheadas())


class EstadisticasCatalogo(APIView):
    permission_classes = [AllowAny]

    @extend_schema(responses=EstadisticasSerializer)
    def get(self, request, version):
        return Response(_estadisticas())


# ── módulo 34: ViewSets ──
from pathlib import Path  # noqa: E402

from django.http import FileResponse  # noqa: E402
from django.shortcuts import redirect  # noqa: E402
from django.utils.decorators import method_decorator  # noqa: E402
from django.utils.translation import gettext as _  # noqa: E402
from django.views.decorators.cache import cache_page  # noqa: E402
from django.views.decorators.http import condition  # noqa: E402
from django.views.decorators.vary import vary_on_headers  # noqa: E402
from rest_framework import viewsets  # noqa: E402
from rest_framework.decorators import action  # noqa: E402
from rest_framework.exceptions import NotFound  # noqa: E402
from rest_framework.filters import OrderingFilter, UnaccentedSearchFilter  # noqa: E402
from rest_framework.parsers import MultiPartParser  # noqa: E402
from rest_framework.permissions import DjangoModelPermissions, IsAuthenticated  # noqa: E402
from storages.backends.s3 import S3Storage  # noqa: E402

from catalogo.models import Autor, Genero  # noqa: E402
from core.api.condiciones import (  # noqa: E402
    CABECERA_IF_MATCH,
    VersionCambiada,
    etag_de,
    version_esperada,
)
from core.api.serializers import ProblemaSerializer  # noqa: E402
from core.idempotencia import CABECERA_IDEMPOTENCIA, idempotente  # noqa: E402
from core.permissions import EsBibliotecario, PuedeBorrarLibros, SoloLectura  # noqa: E402

from .filters import LibroFilter  # noqa: E402
from .serializers import (  # noqa: E402
    AutorSerializer,
    GeneroSerializer,
    LibroListaSerializer,
    LibroListaV2Serializer,
    LibroSerializer,
    LibroV2Serializer,
    PortadaSerializer,
    VaciadoSerializer,
)


def etag_libro(request, pk, **kwargs) -> str | None:
    """Módulo 39: la ETag del detalle es la versión del libro, con una query de una columna (sin
    cargarlo ni serializarlo). Sube con todo lo que cambia el detalle: Libro.save() y signals.py."""
    version = Libro.objects.filter(pk=pk).values_list("version", flat=True).first()
    return None if version is None else str(version)  # None: no existe → el 404 de siempre


# módulo 36: cualquiera autenticado lee; solo el personal escribe
LECTURA_O_PERSONAL = [IsAuthenticated & (SoloLectura | EsBibliotecario)]


EDITAR = extend_schema(
    parameters=[CABECERA_IF_MATCH],
    responses={200: LibroSerializer, 412: ProblemaSerializer, 428: ProblemaSerializer},
)


@extend_schema_view(
    create=extend_schema(parameters=[CABECERA_IDEMPOTENCIA]),
    update=EDITAR,
    partial_update=EDITAR,
)
class LibroViewSet(viewsets.ModelViewSet):
    permission_classes = LECTURA_O_PERSONAL  # (en el módulo 34: DjangoModelPermissions)
    queryset = Libro.objects.none()  # para el esquema OpenAPI
    lookup_value_regex = r"\d+"  # módulo 39: /libros/abc/ no llega a la view (404, no 500)
    filterset_class = LibroFilter  # módulo 37
    search_fields = ["titulo", "=isbn", "autores__nombre"]
    ordering_fields = [
        "titulo",
        "publicado",
        "paginas",
        "ejemplares_disponibles",
    ]  # 🔐 lista blanca
    ordering = ["titulo", "id"]  # el id desempata: paginación estable

    def get_queryset(self):
        qs = Libro.objects.prefetch_related("autores", "generos")
        if self.action == "list":
            # módulo 39: solo las columnas que pinta LibroListaSerializer (ni sinopsis, ni el vector
            # de búsqueda, ni los metadatos JSON) y la anotación solo donde se usa
            return qs.only("id", "titulo", "isbn", "publicado").con_disponibles()
        return qs

    def get_serializer_class(self):
        v2 = self.request.version == "v2"  # módulo 38: el mismo ViewSet sirve las dos versiones
        if self.action == "list":
            return LibroListaV2Serializer if v2 else LibroListaSerializer
        if self.action == "portada":
            return PortadaSerializer
        return LibroV2Serializer if v2 else LibroSerializer

    @action(detail=True, methods=["get", "put"], parser_classes=[MultiPartParser])
    def portada(self, request, pk=None, **kwargs):
        """GET descarga la portada; PUT (multipart, solo personal) la sustituye. Módulo 38."""
        libro = self.get_object()  # get_queryset + permisos (PUT no es SAFE → EsBibliotecario)
        if request.method == "PUT":
            serializer = self.get_serializer(libro, data=request.data)
            serializer.is_valid(raise_exception=True)
            serializer.save()  # la signal del módulo 20 borra la antigua al confirmar
            return Response(serializer.data)
        if not libro.portada:
            raise NotFound(_("Este libro no tiene portada."))
        if isinstance(libro.portada.storage, S3Storage):
            return redirect(libro.portada.url)  # URL firmada de 5 minutos (módulo 20)
        return FileResponse(libro.portada.open("rb"), filename=Path(libro.portada.name).name)

    @method_decorator(condition(etag_func=etag_libro))
    def retrieve(self, request, *args, **kwargs):
        """Módulo 39: ETag. Si el cliente ya tiene esta versión, 304 sin serializar nada."""
        return super().retrieve(request, *args, **kwargs)

    @idempotente  # módulo 39 (el docstring es la descripción en OpenAPI)
    def create(self, request, *args, **kwargs):
        """Con Idempotency-Key, repetir el alta no crea otro libro: devuelve el de la primera vez."""
        return super().create(request, *args, **kwargs)

    # módulo 39: PUT y PATCH (partial_update llama a update); con la ETag nueva, el cliente puede
    # seguir editando sin volver a leer
    def update(self, request, *args, **kwargs):
        """Exige If-Match con la ETag leída: si el libro ha cambiado desde entonces, 412. La
        respuesta trae la ETag nueva."""
        respuesta = super().update(request, *args, **kwargs)
        respuesta["ETag"] = etag_de(self.version_guardada)
        return respuesta

    def perform_update(self, serializer):
        esperada = version_esperada(self.request)  # sin If-Match, 428
        with transaction.atomic():
            # Comparar y guardar sin que otro se cuele entre medias. El bloqueo dura lo que esta
            # escritura, no lo que el usuario tarda en editar: por eso es bloqueo OPTIMISTA
            libros = Libro.objects.select_for_update().values_list("version", flat=True)
            if esperada is not None and libros.get(pk=serializer.instance.pk) != esperada:
                raise VersionCambiada()
            self.version_guardada = serializer.save().version

    # destroy: si tiene préstamos, ProtectedError → 409 "en_uso" (exception handler, módulo 38)

    @extend_schema(request=None, responses=VaciadoSerializer)
    @action(detail=False, methods=["post"], permission_classes=[IsAuthenticated, PuedeBorrarLibros])
    def vaciar(self, request, **kwargs):
        """Borra los libros que nunca se han prestado. Los que tienen préstamos se conservan: el
        historial de los socios (y sus multas) los necesita, y Prestamo los protege (PROTECT)."""
        with transaction.atomic(), una_invalidacion():  # una sola invalidación de la caché
            sin_prestamos = Libro.objects.exclude(ejemplares__prestamos__isnull=False)
            _total, por_modelo = sin_prestamos.delete()  # las signals borran también las portadas
            conservados = Libro.objects.count()
        return Response(
            {"borrados": por_modelo.get("catalogo.Libro", 0), "conservados": conservados}
        )


class AutorViewSet(viewsets.ModelViewSet):
    permission_classes = LECTURA_O_PERSONAL
    queryset = Autor.objects.all()
    serializer_class = AutorSerializer
    lookup_field = "slug"  # /autores/frank-herbert/
    # módulo 37: "garcia" encuentra "García" (necesita la extensión unaccent, módulo 11)
    filter_backends = [UnaccentedSearchFilter, OrderingFilter]
    search_fields = ["nombre", "apellidos"]
    ordering_fields = ["nombre"]
    ordering = ["nombre", "id"]

    def perform_create(self, serializer):
        from django.utils.text import slugify

        serializer.save(slug=slugify(serializer.validated_data["nombre"]))

    @extend_schema(request=AutorSerializer(many=True), responses={201: AutorSerializer(many=True)})
    @action(detail=False, methods=["post"], url_path="en-bloque")
    def en_bloque(self, request, **kwargs):
        """POST /autores/en-bloque/ con una lista de autores: todos o ninguno (módulo 33)."""
        serializer = self.get_serializer(
            data=request.data, many=True, allow_empty=False, max_length=100
        )
        serializer.is_valid(raise_exception=True)  # vacía, más de 100 o algún autor mal: 400
        autores = serializer.save()  # → AutoresEnBloqueSerializer.create: una INSERT
        return Response(self.get_serializer(autores, many=True).data, status=201)


class GeneroViewSet(viewsets.ModelViewSet):
    """Permisos de modelo de Django: se gestionan desde el admin asignando grupos (módulo 36)."""

    permission_classes = [DjangoModelPermissions]
    queryset = Genero.objects.select_related("padre").order_by("nombre")
    lookup_value_regex = r"\d+"
    serializer_class = GeneroSerializer
    pagination_class = None  # lista corta y acotada

    # Módulo 39: igual para todos los usuarios y casi nunca cambia. Varía por idioma (módulo 28)
    @method_decorator(cache_page(60 * 15))
    @method_decorator(vary_on_headers("Accept-Language"))
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)
