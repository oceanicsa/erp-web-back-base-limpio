"""Serializadores para los modelos de la aplicación core."""

import logging
import sys

from rest_framework import serializers

from ..log_entry_presentacion import (
    build_cambios_detallados,
    build_detalle_cambios_corto,
    build_mensaje_cliente,
    build_resumen_usuario,
    es_origen_pos,
    etiqueta_tabla_legible,
)
from ..models import LogEntry

LOGGER = logging.getLogger(__name__)
RUNNING_SERVER = "runserver" in sys.argv


class LogEntrySerializer(serializers.ModelSerializer):

    accion = serializers.SerializerMethodField()
    formatted_timestamp = serializers.SerializerMethodField()
    username = serializers.SerializerMethodField()
    tipo_acceso = serializers.SerializerMethodField()
    user_id = serializers.SerializerMethodField()
    resumen = serializers.SerializerMethodField()
    cambios_detallados = serializers.SerializerMethodField()
    origen_pos = serializers.SerializerMethodField()
    tabla_legible = serializers.SerializerMethodField()
    detalle_cambios_corto = serializers.SerializerMethodField()
    mensaje_cliente = serializers.SerializerMethodField()

    class Meta:
        model = LogEntry
        fields = [
            "id",
            "object_repr",
            "object_id",
            "tabla",
            "tabla_legible",
            "cambios_unidos",
            "detalle_cambios_corto",
            "mensaje_cliente",
            "accion",
            "user_id",
            "username",
            "formatted_timestamp",
            "human_identification",
            "additional_data",
            "tipo_acceso",
            "timestamp",
            "resumen",
            "cambios_detallados",
            "origen_pos",
        ]

    def get_tabla_legible(self, obj):
        return etiqueta_tabla_legible(obj)

    def get_detalle_cambios_corto(self, obj):
        return build_detalle_cambios_corto(obj)

    def get_mensaje_cliente(self, obj):
        return build_mensaje_cliente(obj)

    def get_resumen(self, obj):
        return build_resumen_usuario(obj)

    def get_cambios_detallados(self, obj):
        return build_cambios_detallados(obj)

    def get_origen_pos(self, obj):
        return es_origen_pos(obj)

    def get_username(self, obj):
        try:
            if hasattr(obj, "actor") and obj.actor is not None:
                return (
                    getattr(obj.actor, "username_sin_prefijo", obj.actor.username) or ""
                )
            elif hasattr(obj, "actor_id") and obj.actor_id:
                from django.contrib.auth import get_user_model

                User = get_user_model()
                try:
                    actor = User.objects.get(id=obj.actor_id)
                    return getattr(actor, "username_sin_prefijo", actor.username) or ""
                except User.DoesNotExist:
                    return ""
            return ""
        except Exception:
            return ""

    def get_user_id(self, obj):
        try:
            # Intentar acceder al actor de diferentes formas
            if hasattr(obj, "actor") and obj.actor is not None:
                return obj.actor.id if hasattr(obj.actor, "id") else None
            # Si actor_id existe, usarlo directamente
            elif hasattr(obj, "actor_id") and obj.actor_id:
                return obj.actor_id
            return None
        except Exception:
            return None

    def get_accion(self, obj):
        if obj.action == 0:
            return "Eliminar"
        elif obj.action == 1:
            return "Actualizar"
        elif obj.action == 2:
            return "Crear"
        elif obj.action == 3:
            return "Personalizado"
        else:
            return "Desconocido"

    def get_formatted_timestamp(self, obj):
        return obj.timestamp.strftime("%Y-%m-%d %H:%M:%S")

    def get_tipo_acceso(self, obj):
        """
        Determina el tipo de acceso usando additional_data['tipo_acceso'] directamente,
        con fallback a análisis de texto para compatibilidad.
        """
        if hasattr(obj, "additional_data") and obj.additional_data:
            tipo_acceso = obj.additional_data.get("tipo_acceso")
            if tipo_acceso:
                mapping = {
                    "login_exitoso": "Login Exitoso",
                    "login_fallido": "Acceso Fallido",
                    "logout": "Logout",
                    "google_login": "Login Google",
                }
                return mapping.get(tipo_acceso, tipo_acceso.title())

        changes = obj.changes or ""
        changes_lower = changes.lower()

        if any(
            pattern in changes_lower
            for pattern in [
                "failed login",
                "intento fallido",
                "inicio de sesión fallido",
            ]
        ):
            return "Acceso Fallido"
        elif "google" in changes_lower and "login" in changes_lower:
            return "Login Google"
        elif "logout" in changes_lower or "cierre de sesión" in changes_lower:
            return "Logout"
        elif "login" in changes_lower:
            return "Login Exitoso"
        else:
            return "Otro"


class LogAccesoSerializer(serializers.ModelSerializer):
    """
    Serializer específico para logs de acceso con información más detallada.
    """

    username = serializers.SerializerMethodField()
    user_id = serializers.SerializerMethodField()
    tipo_acceso = serializers.SerializerMethodField()
    fecha_hora = serializers.SerializerMethodField()
    detalles = serializers.SerializerMethodField()
    user_agent = serializers.SerializerMethodField()

    class Meta:
        model = LogEntry
        fields = [
            "id",
            "username",
            "user_id",
            "tipo_acceso",
            "fecha_hora",
            "detalles",
            "user_agent",
            "timestamp",
        ]

    def get_username(self, obj):
        if obj.actor:
            return (
                getattr(obj.actor, "username_sin_prefijo", obj.actor.username)
                or "Usuario Desconocido"
            )
        return "Usuario Desconocido"

    def get_user_id(self, obj):
        return obj.actor.id if obj.actor else None

    def get_user_agent(self, obj):
        return obj.additional_data.get("user_agent", "") if obj.additional_data else ""

    def get_tipo_acceso(self, obj):
        changes = obj.changes or ""
        changes_lower = changes.lower()

        if "failed login" in changes_lower:
            return "Acceso Fallido"
        elif "login" in changes_lower and "fallido" not in changes_lower:
            return "Login Exitoso"
        elif "logout" in changes_lower:
            return "Logout"
        elif "google" in changes_lower:
            return "Login Google"
        else:
            return "Otro"

    def get_fecha_hora(self, obj):
        return obj.timestamp.strftime("%Y-%m-%d %H:%M:%S")

    def get_detalles(self, obj):
        """
        Extrae detalles específicos del log de acceso.
        """
        changes = obj.changes or ""

        if "Failed login attempt for user" in changes:
            # Extraer usuario del intento fallido
            try:
                user_part = changes.split("Failed login attempt for user")[1]
                user = user_part.split("from")[0].strip()
                return f"Intento fallido para usuario: {user}"
            except Exception:
                return changes
        elif "login exitoso" in changes.lower():
            return "Inicio de sesión exitoso"
        elif "logout" in changes.lower():
            return "Cierre de sesión"
        else:
            return changes
