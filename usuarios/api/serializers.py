# usuarios/api/serializers.py
from django.contrib.auth import get_user_model, password_validation
from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils.translation import gettext as _
from rest_framework import serializers

from core.permissions import es_personal

Usuario = get_user_model()


def validar_password(password: str, usuario) -> None:
    """Los AUTH_PASSWORD_VALIDATORS de Django, convertidos en error de DRF (400, no 500)."""
    try:
        password_validation.validate_password(password, user=usuario)
    except DjangoValidationError as error:
        raise serializers.ValidationError(list(error.messages)) from error


class UsuarioSerializer(serializers.ModelSerializer):
    # Módulo 51: el frontend necesita saber qué puede hacer el usuario para mostrar u ocultar
    # botones (*appSiPermiso) y menús. Solo es UX: la API sigue comprobando cada permiso.
    es_personal = serializers.SerializerMethodField()
    permisos = serializers.SerializerMethodField()

    class Meta:
        model = Usuario
        fields = [
            "id",
            "email",
            "nombre",
            "apellidos",
            "idioma",
            "zona_horaria",
            "fecha_alta",
            "es_personal",
            "permisos",
        ]
        read_only_fields = ["id", "email", "fecha_alta"]  # el email no se cambia con un PATCH

    def get_es_personal(self, usuario) -> bool:
        return es_personal(usuario)

    def get_permisos(self, usuario) -> list[str]:
        return sorted(usuario.get_all_permissions())  # "catalogo.add_libro", …


class RegistroSerializer(serializers.Serializer):
    """Solo datos que no son secretos: la contraseña se elige al completar el registro."""

    email = serializers.EmailField()
    nombre = serializers.CharField(max_length=150, required=False, allow_blank=True)
    apellidos = serializers.CharField(max_length=150, required=False, allow_blank=True)

    def validate_email(self, email):
        # Sin comprobar si ya existe: la respuesta es la misma para un email nuevo o registrado
        return Usuario.objects.normalize_email(email).lower()


class CompletarRegistroSerializer(serializers.Serializer):
    uid = serializers.CharField()
    token = serializers.CharField()
    password = serializers.CharField(write_only=True, style={"input_type": "password"})


class CambiarPasswordSerializer(serializers.Serializer):
    actual = serializers.CharField(write_only=True)
    nueva = serializers.CharField(write_only=True)

    def validate_actual(self, valor):
        if not self.context["request"].user.check_password(valor):
            raise serializers.ValidationError(_("La contraseña actual no es correcta."))
        return valor

    def validate_nueva(self, valor):
        validar_password(valor, self.context["request"].user)
        return valor


class ConfirmarRecuperacionSerializer(serializers.Serializer):
    uid = serializers.CharField()
    token = serializers.CharField()
    password = serializers.CharField(write_only=True)


# ── Solo para documentar (OpenAPI, módulo 38): las vistas de auth no usan GenericAPIView ──
class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True)


class AccessSerializer(serializers.Serializer):
    access = serializers.CharField(help_text="JWT de acceso; el refresh va en una cookie HttpOnly")


class EmailSerializer(serializers.Serializer):
    """El body de pedir la recuperación. Un email mal escrito es un 400, que no dice nada de qué cuentas existen."""

    email = serializers.EmailField()
