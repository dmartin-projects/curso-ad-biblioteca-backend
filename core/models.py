# core/models.py   (crea la app: uv run python manage.py startapp core y añádela a LOCAL_APPS)
from django.conf import settings
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.core.serializers.json import DjangoJSONEncoder
from django.db import models
from django.db.models.functions import Now


class ModeloConFechas(models.Model):
    creado = models.DateTimeField(auto_now_add=True)
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class Nota(models.Model):
    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE)
    object_id = models.PositiveBigIntegerField()
    objeto = GenericForeignKey("content_type", "object_id")  # no es una columna

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE
    )  # quien la escribe
    texto = models.TextField()
    creada = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["content_type", "object_id"])]  # imprescindible
        ordering = ["-creada"]

    def __str__(self):
        return self.texto[:50]


class ClaveIdempotencia(models.Model):
    """Módulo 39: una Idempotency-Key ya vista y lo que respondimos (core/idempotencia.py)."""

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+"
    )
    clave = models.CharField(max_length=255)
    huella = models.CharField(max_length=64)  # sha256 del método, la ruta y el cuerpo
    completada = models.BooleanField(default=False)  # False: la primera aún se está ejecutando
    status = models.PositiveSmallIntegerField(null=True)
    cuerpo = models.JSONField(null=True, encoder=DjangoJSONEncoder)  # Decimal y fechas, como texto
    creada = models.DateTimeField(db_default=Now())

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["usuario", "clave"], name="clave_idempotencia_unica")
        ]
        # la purga diaria busca por fecha
        indexes = [models.Index(fields=["creada"], name="clave_idempotencia_creada")]

    def __str__(self):
        return self.clave
