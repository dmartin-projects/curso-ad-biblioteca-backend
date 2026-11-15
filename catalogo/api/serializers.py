# catalogo/api/serializers.py
from django.core.validators import FileExtensionValidator
from django.db import transaction
from django.utils import timezone
from django.utils.text import slugify
from django.utils.translation import gettext as _
from rest_framework import serializers

from catalogo import services
from catalogo.busqueda import actualizar_busqueda
from catalogo.fields import ISBNField
from catalogo.models import Autor, Autoria, Genero, Libro
from core.validators import TamanoMaximoValidator, TipoRealValidator

from .fields import ISBNSerializerField


class BaseSerializer(serializers.ModelSerializer):
    """Normaliza el ISBN ANTES de validar longitud y unicidad (ver §6)."""

    serializer_field_mapping = {
        **serializers.ModelSerializer.serializer_field_mapping,
        ISBNField: ISBNSerializerField,
    }


class AutoresEnBloqueSerializer(serializers.ListSerializer):
    """Módulo 33: AutorSerializer(data=[...], many=True) crea esta lista. Cada autor lo valida
    AutorSerializer, como siempre; aquí va lo que solo se ve mirando la lista entera: nombres
    repetidos, entre ellos o con los que ya existen. Con una query para todos, no una por autor."""

    def to_internal_value(self, data):
        autores = super().to_internal_value(data)  # aquí ya saltan los errores de cada autor
        slugs = [slugify(a["nombre"]) for a in autores]
        existentes = set(Autor.objects.filter(slug__in=slugs).values_list("slug", flat=True))
        errores, vistos = {}, set()
        for posicion, slug in enumerate(slugs):
            if slug in existentes or slug in vistos:
                errores[posicion] = {"nombre": [_("Ya hay un autor con este nombre.")]}
            vistos.add(slug)
        if errores:  # indexados por posición, la misma forma que los de cada autor (DRF 3.18)
            raise serializers.ValidationError(errores)
        return autores

    def create(self, validated_data):
        return services.crear_autores(validated_data)


class AutorSerializer(serializers.ModelSerializer):
    class Meta:
        model = Autor
        fields = ["id", "nombre", "apellidos", "slug", "nacimiento"]
        read_only_fields = ["slug"]
        list_serializer_class = AutoresEnBloqueSerializer  # con many=True (módulo 33)


class GeneroSerializer(serializers.ModelSerializer):
    class Meta:
        model = Genero
        fields = ["id", "nombre", "padre"]


class LibroListaSerializer(BaseSerializer):
    """Pocos campos para listados. Espera Libro.objects.para_listado().con_disponibles()."""

    autores = serializers.StringRelatedField(many=True)
    generos = serializers.SlugRelatedField(many=True, read_only=True, slug_field="nombre")
    ejemplares_disponibles = serializers.IntegerField(read_only=True)  # de un annotate()

    class Meta:
        model = Libro
        fields = [
            "id",
            "titulo",
            "isbn",
            "publicado",
            "autores",
            "generos",
            "ejemplares_disponibles",
        ]


class LibroSerializer(BaseSerializer):
    """Objeto para leer (autores), ids para escribir (autores_ids)."""

    autores = AutorSerializer(many=True, read_only=True)
    autores_ids = serializers.PrimaryKeyRelatedField(
        source="autores", queryset=Autor.objects.all(), many=True, write_only=True
    )
    generos = serializers.PrimaryKeyRelatedField(
        queryset=Genero.objects.all(), many=True, required=False
    )

    class Meta:
        model = Libro
        fields = [
            "id",
            "titulo",
            "isbn",
            "publicado",
            "paginas",
            "sinopsis",
            "autores",
            "autores_ids",
            "generos",
        ]

    def validate_publicado(self, valor):
        if valor and valor > timezone.localdate():
            raise serializers.ValidationError(_("La fecha de publicación no puede ser futura."))
        return valor

    def validate_autores_ids(self, autores):
        if not autores:
            raise serializers.ValidationError(_("Indica al menos un autor."))
        if len(set(autores)) != len(autores):
            raise serializers.ValidationError(_("Hay autores repetidos."))
        return autores

    @transaction.atomic
    def create(self, validated_data):
        autores = validated_data.pop("autores", [])
        generos = validated_data.pop("generos", [])
        libro = Libro.objects.create(**validated_data)
        Autoria.objects.bulk_create(
            Autoria(libro=libro, autor=autor, orden=orden) for orden, autor in enumerate(autores)
        )
        libro.generos.set(generos)
        # bulk_create no emite m2m_changed: el vector de búsqueda (módulo 15) no se enteraría
        actualizar_busqueda(libro.pk)
        return libro

    @transaction.atomic
    def update(self, libro, validated_data):
        autores = validated_data.pop("autores", None)
        generos = validated_data.pop("generos", None)
        for campo, valor in validated_data.items():
            setattr(libro, campo, valor)
        libro.save()
        if autores is not None:  # PATCH sin autores: no tocarlos
            libro.autoria_set.all().delete()
            Autoria.objects.bulk_create(
                Autoria(libro=libro, autor=a, orden=i) for i, a in enumerate(autores)
            )
            actualizar_busqueda(libro.pk)
        if generos is not None:
            libro.generos.set(generos)
        return libro


class PortadaSerializer(serializers.ModelSerializer):
    """PUT /libros/{id}/portada/ (multipart)."""

    # Declarar el campo sustituye a los validadores del modelo: se repiten los del módulo 20
    portada = serializers.ImageField(
        validators=[
            FileExtensionValidator(["jpg", "jpeg", "png", "webp"]),
            TamanoMaximoValidator(2),
            TipoRealValidator(["image/jpeg", "image/png", "image/webp"]),
        ]
    )

    class Meta:
        model = Libro
        fields = ["portada"]

    def to_representation(self, libro):
        request = self.context.get("request")
        url = libro.portada.url if libro.portada else None
        return {"portada": request.build_absolute_uri(url) if (url and request) else url}


class VaciadoSerializer(serializers.Serializer):
    """Resultado de vaciar el catálogo."""

    borrados = serializers.IntegerField(help_text="Libros borrados (nunca se habían prestado).")
    conservados = serializers.IntegerField(
        help_text="Libros que se quedan por su historial de préstamos."
    )


# ── módulo 38: v2 del contrato de libros ──
def _en_v2(campos: list[str]) -> list[str]:
    return ["fecha_publicacion" if c == "publicado" else c for c in campos]


class LibroListaV2Serializer(LibroListaSerializer):
    """v2: "publicado" se llama "fecha_publicacion". Renombrar un campo rompe a los clientes que
    lo leen: por eso es otra versión y no un cambio en v1."""

    fecha_publicacion = serializers.DateField(source="publicado", read_only=True)

    class Meta(LibroListaSerializer.Meta):
        fields = _en_v2(LibroListaSerializer.Meta.fields)


class LibroV2Serializer(LibroSerializer):
    fecha_publicacion = serializers.DateField(source="publicado", required=False, allow_null=True)

    class Meta(LibroSerializer.Meta):
        fields = _en_v2(LibroSerializer.Meta.fields)

    def validate_fecha_publicacion(self, valor):
        return self.validate_publicado(valor)  # la misma regla que v1, con el nombre de v2
