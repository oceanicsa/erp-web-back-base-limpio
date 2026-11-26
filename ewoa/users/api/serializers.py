import re
import secrets

from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from django.db import IntegrityError
from django.db.models import Q
from rest_framework import serializers

from ewoa.inventory.models import Bodega
from ewoa.inventory.serializers.bodega import BodegaDisplaySerializer
from ewoa.users.models import LogAcceso, LogEstadisticaFuncionalidad, UsuarioFavorito
from ewoa.users.services.user_role_service import (
    infer_user_role_type,
    resolve_role_configuration,
)

User = get_user_model()

_EMPRESA_EMAIL_PREFIX_RE = re.compile(r"^\d+_.+@.+", re.IGNORECASE)


def _apply_user_bodega_api_fields(instance, data: dict) -> None:
    from ewoa.users.utils import resolve_user_bodega_for_api

    bodega_api = resolve_user_bodega_for_api(instance)
    if bodega_api:
        data["bodega"] = bodega_api["id"]
        data["bodega_prefijo"] = bodega_api.get("prefijo")
        data["bodega_display_name"] = bodega_api.get("display_name")
    else:
        data["bodega_prefijo"] = None
        data["bodega_display_name"] = None


def _email_lleva_prefijo_empresa(value: str) -> bool:
    """True si el correo ya incluye prefijo de empresa (ej. 378_usuario@dominio.com)."""
    return bool(_EMPRESA_EMAIL_PREFIX_RE.match((value or "").strip()))


def _is_django_password_hash(value: str) -> bool:
    """True si el valor parece un hash de contraseña de Django (no una contraseña en claro)."""
    if not value or not isinstance(value, str):
        return False
    prefix = (value.strip() or "")[:20]
    return (
        prefix.startswith("pbkdf2_")
        or prefix.startswith("argon2")
        or prefix.startswith("bcrypt")
        or prefix.startswith("scrypt")
    )


def _email_base_from_value(email_value: str) -> str:
    """Correo lógico sin prefijo empresa_N_."""
    current = (email_value or "").strip().lower()
    if "_" in current:
        prefix, rest = current.split("_", 1)
        if prefix.isdigit():
            return rest
    return current


def _username_base_from_email(email_base: str) -> str:
    """Parte local del correo (antes de @) para username."""
    correo = (email_base or "").strip().lower()
    if "@" not in correo:
        return correo
    return correo.split("@", 1)[0]


def _credenciales_prefijadas_por_empresa(
    empresa_id: int | None, email_base: str, username_base: str
) -> tuple[str, str]:
    if empresa_id is not None:
        return f"{empresa_id}_{username_base}", f"{empresa_id}_{email_base}"
    return username_base, email_base


class GroupSerializer(serializers.ModelSerializer):
    class Meta:
        model = Group
        fields = "__all__"


class PermissionSerializer(serializers.ModelSerializer):
    value = serializers.SerializerMethodField()
    display_name = serializers.SerializerMethodField()
    nombre_espanol = serializers.SerializerMethodField()

    class Meta:
        model = Permission
        fields = ["value", "display_name", "nombre_espanol"]

    def get_value(self, obj):
        return obj.id

    def get_display_name(self, obj):
        return obj.name

    def get_nombre_espanol(self, obj):
        """Obtiene el nombre en español del permiso"""
        # Usar la traducción guardada en la base de datos
        if hasattr(obj, "traduccion_espanol") and obj.traduccion_espanol:
            return obj.traduccion_espanol.nombre_espanol

        # Si no hay traducción, devolver el nombre original
        return obj.name


class PermissionSerializerCodeName(serializers.ModelSerializer):
    value = serializers.SerializerMethodField()
    display_name = serializers.SerializerMethodField()

    class Meta:
        model = Permission
        fields = ["value", "display_name"]

    def get_value(self, obj):
        return obj.id

    def get_display_name(self, obj):
        return obj.codename


class GroupListSerializer(serializers.ModelSerializer):
    class Meta:
        model = Group
        fields = ["id", "name"]


class GrupoDisplaySerializer(serializers.ModelSerializer):
    permissions = PermissionSerializer(many=True)

    class Meta:
        model = Group
        fields = "__all__"


class UserPermissionSerializer(serializers.ModelSerializer):
    user_permissions = PermissionSerializer(many=True)

    class Meta:
        model = User
        fields = ["user_permissions"]


class UserGroupsSerializer(serializers.ModelSerializer):
    groups = GroupListSerializer(many=True)

    class Meta:
        model = User
        fields = ["groups"]


class UserSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True)
    empresa = serializers.SerializerMethodField()
    user_permissions_codenames = serializers.SerializerMethodField()
    group_permissions_codenames = serializers.SerializerMethodField()
    all_permissions_codenames = serializers.SerializerMethodField()
    bodega_id = serializers.SerializerMethodField()
    bodega_prefijo = serializers.SerializerMethodField()
    role_type = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = "__all__"
        extra_kwargs = {
            "url": {"view_name": "api:user-detail", "lookup_field": "username"},
            "password": {"write_only": True},
        }

    def to_representation(self, instance):
        """
        En respuestas de detalle/update, exponer username y email sin prefijo de empresa.
        Así el front nunca ve valores como '14_correo@dominio.com'.
        """
        data = super().to_representation(instance)
        # Usar propiedades helper definidas en el modelo User
        data["username"] = getattr(instance, "username_sin_prefijo", instance.username)
        data["email"] = getattr(instance, "email_sin_prefijo", instance.email)
        _apply_user_bodega_api_fields(instance, data)
        return data

    def get_empresa(self, obj):
        if not obj.empresa:
            return None
        from ewoa.core.services.plan_admin_service import (
            ESTADO_RENOVACION_ACTIVO,
            get_plan_suscripcion_from_admin,
        )

        data = get_plan_suscripcion_from_admin(obj.empresa_id)
        if data:
            plan = data.get("plan_suscripcion")
            estado = data.get("estado_renovacion")
            if plan is not None and estado != ESTADO_RENOVACION_ACTIVO:
                data["plan_suscripcion"] = None
                plan = None
            data["is_trial"] = bool(plan and plan.get("is_trial", False))
            return data
        # Fallback si admin no está disponible o no tiene plan: datos básicos de empresa
        return {
            "id": obj.empresa.id,
            "nit": obj.empresa.nit,
            "razon_social": obj.empresa.razon_social,
            "es_empresa_principal": obj.empresa.es_empresa_principal,
            "estado_renovacion": None,
            "estado_renovacion_display": None,
            "en_mora": False,
            "dias_en_mora": 0,
            "mostrar_aviso_mora": False,
            "plan_suscripcion": None,
            "is_trial": False,
            "certificado_digital": None,
            "plan_onboarding_resuelto": False,
            "requiere_modal_seleccion_plan": False,
        }

    def get_bodega_id(self, obj):
        from ewoa.users.utils import resolve_user_bodega_for_api

        bodega_api = resolve_user_bodega_for_api(obj)
        return bodega_api["id"] if bodega_api else None

    def get_bodega_prefijo(self, obj):
        from ewoa.users.utils import resolve_user_bodega_for_api

        bodega_api = resolve_user_bodega_for_api(obj)
        return bodega_api.get("prefijo") if bodega_api else None

    def _reset_tenant_connection_for_user(self, obj):
        if not getattr(obj, "empresa_id", None):
            return
        try:
            from ewoa.core.services.company_db_resolver import get_company_db_name
            from ewoa.users.utils import reset_company_db_connection

            reset_company_db_connection(get_company_db_name(obj.empresa_id))
        except Exception:
            pass

    def get_user_permissions_codenames(self, obj):
        """
        Retorna los codenames de los permisos del usuario (directos + grupos).
        """
        if obj.is_superuser:
            return []

        # Obtener permisos directos del usuario
        user_perms = set(obj.user_permissions.values_list("codename", flat=True))

        # Obtener permisos de los grupos del usuario
        group_perms = set(
            Permission.objects.filter(group__user=obj)
            .values_list("codename", flat=True)
            .distinct()
        )
        # Combinar ambos y retornar ordenados
        all_perms = user_perms.union(group_perms)
        return sorted(list(all_perms))

    def get_group_permissions_codenames(self, obj):
        """
        Retorna los codenames de los permisos de los grupos a los que pertenece el usuario.
        """
        if obj.is_superuser:
            return []
        # Obtener permisos de todos los grupos del usuario
        group_permissions = Permission.objects.filter(group__user=obj).distinct()
        return list(group_permissions.values_list("codename", flat=True))

    def get_all_permissions_codenames(self, obj):
        """
        Retorna todos los codenames de permisos del usuario (directos + grupos).
        """
        if obj.is_superuser:
            return []
        user_perms = set(self.get_user_permissions_codenames(obj))
        group_perms = set(self.get_group_permissions_codenames(obj))
        all_perms = user_perms.union(group_perms)
        return sorted(list(all_perms))

    def get_role_type(self, obj):
        return infer_user_role_type(obj)

    def create(self, validated_data):
        """
        Crear usuario con contraseña encriptada usando create_user().
        """
        request = self.context.get("request")
        current_user = request.user if request else None

        # Asignar empresa automáticamente si no se especifica
        if (
            not validated_data.get("empresa")
            and current_user
            and hasattr(current_user, "empresa")
        ):
            validated_data["empresa"] = current_user.empresa

        # Usar create_user que encripta la contraseña automáticamente
        user = User.objects.create_user(
            username=validated_data["username"],
            email=validated_data.get("email"),
            password=validated_data["password"],
            **{
                k: v
                for k, v in validated_data.items()
                if k not in ["username", "password", "email"]
            },
        )
        from ewoa.users.utils import sync_user_to_company_db

        sync_user_to_company_db(user)
        return user

    def update(self, instance, validated_data):
        password = validated_data.pop("password", None)
        if password:
            instance.set_password(password)
        return super().update(instance, validated_data)


class UserReadSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True)
    user_permissions = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = "__all__"
        extra_kwargs = {
            "url": {"view_name": "api:user-detail", "lookup_field": "username"},
            "password": {"write_only": True},
        }

    def get_user_permissions(self, obj):
        user_permissions = obj.user_permissions.all()
        group_permissions = Permission.objects.filter(group__user=obj)
        combined_permissions = set(user_permissions) | set(group_permissions)
        return PermissionSerializerCodeName(combined_permissions, many=True).data


class UserCreateSerializer(serializers.ModelSerializer):
    """
    Serializer para crear y actualizar usuarios.
    La contraseña se encripta automáticamente usando create_user() o set_password().
    """

    password = serializers.CharField(write_only=True, required=False, allow_blank=True)
    role_type = serializers.CharField(write_only=True, required=False, allow_blank=True)

    class Meta:
        model = User
        fields = "__all__"
        extra_kwargs = {
            "password": {"write_only": True, "required": False, "allow_blank": True},
            "username": {"required": False, "allow_blank": True},
            # UniqueValidator del modelo corre ANTES que validate_email; desactivarlo
            # y validar unicidad tras prefijar correo por empresa.
            "email": {"validators": []},
        }

    def validate_email(self, value):
        """
        Normaliza a email prefijado por empresa y valida unicidad sobre ese valor.

        El front envía/recibe email_sin_prefijo. El UniqueValidator por defecto de DRF
        se ejecuta antes que validate_email y compara el correo crudo → USR_0003 falso.
        """
        raw_email = (value or "").strip().lower()
        if not raw_email:
            raise serializers.ValidationError("El correo electrónico es obligatorio")
        try:
            validate_email(raw_email)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(str(exc.messages[0])) from exc

        email_base = _email_base_from_value(raw_email)
        username_base = _username_base_from_email(email_base)
        if not username_base:
            raise serializers.ValidationError(
                "El correo debe tener una parte válida antes del @"
            )

        empresa_id = None
        if self.instance is not None:
            empresa_id = getattr(self.instance, "empresa_id", None)
        else:
            request = self.context.get("request")
            current_user = getattr(request, "user", None) if request else None
            if current_user and getattr(current_user, "empresa_id", None):
                empresa_id = current_user.empresa_id

        _prefixed_username, prefixed_email = _credenciales_prefijadas_por_empresa(
            empresa_id, email_base, username_base
        )

        dup_qs = User.all_objects.filter(email__iexact=prefixed_email, is_deleted=False)
        if self.instance is not None:
            dup_qs = dup_qs.exclude(pk=self.instance.pk)
        if dup_qs.exists():
            raise serializers.ValidationError(
                "Ya existe un usuario con este correo electrónico."
            )

        return prefixed_email

    def create(self, validated_data):
        """
        Crear usuario: email obligatorio; username = parte local del correo;
        contraseña opcional (si no viene, temporal hasta reutilizar hash o reset).
        """
        request = self.context.get("request")
        current_user = request.user if request else None

        validated_data.pop("username", None)

        prefixed_email = (validated_data.get("email") or "").strip().lower()
        if not prefixed_email:
            raise serializers.ValidationError(
                {"email": "El correo electrónico es obligatorio"}
            )

        password_plain = (validated_data.pop("password", None) or "").strip()
        if password_plain and _is_django_password_hash(password_plain):
            password_plain = ""

        # Asignar empresa automáticamente si no se especifica
        if (
            not validated_data.get("empresa")
            and current_user
            and hasattr(current_user, "empresa")
            and current_user.empresa
        ):
            validated_data["empresa"] = current_user.empresa

        empresa_id = (
            current_user.empresa.id if current_user and current_user.empresa else None
        )

        role_type = validated_data.pop("role_type", None)
        groups = validated_data.pop("groups", [])
        user_permissions = validated_data.pop("user_permissions", [])
        role_config = resolve_role_configuration(
            role_type=role_type,
            groups=list(groups),
            user_permissions=list(user_permissions),
        )

        email_base = _email_base_from_value(prefixed_email)
        username_base = _username_base_from_email(email_base)
        prefixed_username, prefixed_email = _credenciales_prefijadas_por_empresa(
            empresa_id, email_base, username_base
        )
        validated_data["email"] = prefixed_email

        if not validated_data.get("name"):
            validated_data["name"] = username_base

        create_password = password_plain or secrets.token_urlsafe(32)
        extra_fields = {
            k: v
            for k, v in validated_data.items()
            if k not in ["username", "password", "email", "is_staff", "is_superuser"]
        }

        # Si existe una fila reutilizable para este correo prefijado, reutilizarla:
        # - soft delete (is_deleted=True), o
        # - inactiva (is_active=False)
        # Así evitamos chocar contra el índice único de email al "crear de nuevo".
        existing_reusable_user = User.all_objects.filter(
            email__iexact=prefixed_email
        ).first()
        can_reuse_existing = bool(
            existing_reusable_user
            and (
                getattr(existing_reusable_user, "is_deleted", False)
                or not getattr(existing_reusable_user, "is_active", True)
            )
        )

        if can_reuse_existing:
            # Validación defensiva por username único (evitar conflicto con otro registro).
            username_taken = (
                User.all_objects.filter(username__iexact=prefixed_username)
                .exclude(id=existing_reusable_user.id)
                .exists()
            )
            if username_taken:
                raise serializers.ValidationError(
                    {"username": "Ya existe un usuario con el nombre especificado"}
                )

            existing_reusable_user.username = prefixed_username
            existing_reusable_user.email = prefixed_email
            existing_reusable_user.is_deleted = False
            existing_reusable_user.is_active = extra_fields.get("is_active", True)
            existing_reusable_user.is_staff = role_config.is_staff
            existing_reusable_user.is_superuser = role_config.is_superuser
            if password_plain:
                existing_reusable_user.set_password(password_plain)

            for field_name, field_value in extra_fields.items():
                setattr(existing_reusable_user, field_name, field_value)

            existing_reusable_user.save()
            user = existing_reusable_user
        else:
            # Usar create_user que encripta la contraseña automáticamente
            try:
                user = User.objects.create_user(
                    username=prefixed_username,
                    email=prefixed_email,
                    password=create_password,
                    is_staff=role_config.is_staff,
                    is_superuser=role_config.is_superuser,
                    **extra_fields,
                )
            except IntegrityError as exc:
                # Blindaje final ante carreras de concurrencia o estado inconsistente.
                if "users_user_email_key" in str(exc) or "duplicate key value" in str(
                    exc
                ):
                    exc_text = str(exc)
                    if "users_user_username_key" in exc_text:
                        raise serializers.ValidationError(
                            {
                                "username": "Ya existe un usuario con el nombre especificado"
                            }
                        )
                    raise serializers.ValidationError(
                        {"email": "Ya existe un usuario con el correo especificado"}
                    )
                raise

        # Sincronizar en BD empresa ANTES de grupos/permisos: el router envía
        # users_user_groups a la BD de la empresa y exige que exista users_user.
        from ewoa.users.services.user_role_service import (
            assign_role_config_to_user_in_tenant,
        )
        from ewoa.users.utils import sync_user_to_company_db

        sync_user_to_company_db(user)

        assign_role_config_to_user_in_tenant(user, role_config)

        sync_user_to_company_db(user)
        return user

    def update(self, instance, validated_data):
        """
        Actualizar usuario con manejo correcto de contraseña y campos many-to-many.
        """
        role_type = validated_data.pop("role_type", None)
        # Separar campos many-to-many para manejarlos después
        groups = validated_data.pop("groups", None)
        user_permissions = validated_data.pop("user_permissions", None)

        password = (validated_data.pop("password", None) or "").strip()
        if password and not _is_django_password_hash(password):
            instance.set_password(password)

        validated_data.pop("username", None)

        if "email" in validated_data:
            prefixed_email = (validated_data.get("email") or "").strip().lower()
            if not prefixed_email:
                raise serializers.ValidationError(
                    {"email": "El correo electrónico es obligatorio"}
                )
            email_base = _email_base_from_value(prefixed_email)
            username_base = _username_base_from_email(email_base)
            if not username_base:
                raise serializers.ValidationError(
                    {"email": "El correo debe tener una parte válida antes del @"}
                )
            empresa_id = instance.empresa_id
            prefixed_username, prefixed_email = _credenciales_prefijadas_por_empresa(
                empresa_id, email_base, username_base
            )
            validated_data["username"] = prefixed_username
            validated_data["email"] = prefixed_email
            if not validated_data.get("name"):
                validated_data["name"] = username_base

        # Actualizar todos los demás campos
        for attr, value in validated_data.items():
            setattr(instance, attr, value)

        # Guardar la instancia primero para que los cambios se apliquen
        instance.save()

        from ewoa.users.utils import sync_user_to_company_db

        if groups is not None or user_permissions is not None or role_type is not None:
            # Fila en BD empresa antes de M2M (mismo motivo que en create).
            sync_user_to_company_db(instance)

            role_config = resolve_role_configuration(
                role_type=role_type,
                groups=list(groups or []),
                user_permissions=list(user_permissions or []),
            )
            from ewoa.users.services.user_role_service import (
                assign_role_config_to_user_in_tenant,
            )

            assign_role_config_to_user_in_tenant(instance, role_config)
            instance.is_staff = role_config.is_staff
            instance.is_superuser = role_config.is_superuser
            instance.save(update_fields=["is_staff", "is_superuser"])

        sync_user_to_company_db(instance)
        return instance


class AllUsersSerializer(serializers.ModelSerializer):
    user_permissions_codenames = serializers.SerializerMethodField()
    group_permissions_codenames = serializers.SerializerMethodField()
    all_permissions_codenames = serializers.SerializerMethodField()
    role_type = serializers.SerializerMethodField()
    """ bodega = serializers.SerializerMethodField() """

    class Meta:
        model = User
        fields = "__all__"
        extra_kwargs = {
            "password": {"write_only": True, "required": False, "allow_blank": True},
        }

    def to_representation(self, instance):
        """En listas y exportación se muestran username y email sin el prefijo de empresa.
        No exponer el hash de contraseña para evitar que un PATCH lo reenvíe y se re-hashee.
        """
        data = super().to_representation(instance)
        data["username"] = instance.username_sin_prefijo
        data["email"] = instance.email_sin_prefijo
        data.pop("password", None)
        from ewoa.users.services.estado_acceso_usuario_service import (
            resolve_estado_acceso_usuario,
        )

        data.update(resolve_estado_acceso_usuario(instance))
        _apply_user_bodega_api_fields(instance, data)
        return data

    def get_user_permissions_codenames(self, obj):
        """
        Retorna los codenames de los permisos del usuario (directos + grupos).
        """
        if obj.is_superuser:
            return []

        # Obtener permisos directos del usuario
        user_perms = set(obj.user_permissions.values_list("codename", flat=True))

        # Obtener permisos de los grupos del usuario
        group_perms = set(
            Permission.objects.filter(group__user=obj)
            .values_list("codename", flat=True)
            .distinct()
        )

        # Combinar ambos y retornar ordenados
        all_perms = user_perms.union(group_perms)
        return sorted(list(all_perms))

    def get_group_permissions_codenames(self, obj):
        """
        Retorna los codenames de los permisos de los grupos a los que pertenece el usuario.
        """
        if obj.is_superuser:
            return []
        # Obtener permisos de todos los grupos del usuario
        group_permissions = Permission.objects.filter(group__user=obj).distinct()
        return list(group_permissions.values_list("codename", flat=True))

    def get_all_permissions_codenames(self, obj):
        """
        Retorna todos los codenames de permisos del usuario (directos + grupos).
        """
        if obj.is_superuser:
            return []
        user_perms = set(self.get_user_permissions_codenames(obj))
        group_perms = set(self.get_group_permissions_codenames(obj))
        all_perms = user_perms.union(group_perms)
        return sorted(list(all_perms))

    def get_role_type(self, obj):
        return infer_user_role_type(obj)

    """ def get_bodega(self, obj):
        if obj.bodega:
            return BodegaDisplaySerializer(obj.bodega).data
        else:
            return None """

    def create(self, validated_data):
        """
        Crear usuario con contraseña encriptada y empresa asignada.
        """
        request = self.context.get("request")
        current_user = request.user if request else None

        # Asignar empresa automáticamente si no se especifica
        if (
            not validated_data.get("empresa")
            and current_user
            and hasattr(current_user, "empresa")
        ):
            validated_data["empresa"] = current_user.empresa

        # Separar campos many-to-many para manejarlos después
        groups = validated_data.pop("groups", [])
        user_permissions = validated_data.pop("user_permissions", [])
        bodega = validated_data.pop("bodega", None)

        if bodega:
            validated_data["bodega"] = bodega

        # Usar create_user que encripta la contraseña automáticamente
        user = User.objects.create_user(
            username=validated_data["username"],
            email=validated_data.get("email"),
            password=validated_data["password"],  # ✅ Se encripta automáticamente
            **{
                k: v
                for k, v in validated_data.items()
                if k not in ["username", "password", "email"]
            },
        )

        from ewoa.users.utils import sync_user_to_company_db

        sync_user_to_company_db(user)

        # Asignar grupos de la empresa específica si existen
        if user.empresa and groups:
            try:
                # Cambiar temporalmente a la BD de la empresa para obtener grupos
                from django.db import connections

                # Obtener grupos de la BD de la empresa
                with connections[user.empresa.bd_schema].cursor() as cursor:
                    cursor.execute(
                        "SELECT id, name FROM auth_group WHERE id = ANY(%s)", [groups]
                    )
                    grupos_existentes = cursor.fetchall()

                if grupos_existentes:
                    # Si existen en la empresa, asignarlos
                    user.groups.set(groups)
                    if user_permissions:
                        user.user_permissions.set(user_permissions)
            except Exception:
                # Si falla, simplemente continuar (no romper la creación)
                pass

        return user

    def update(self, instance, validated_data):
        """
        Actualizar usuario con manejo correcto de campos many-to-many y otros campos.
        Solo se actualiza la contraseña si se envía un valor nuevo que no sea un hash
        (evita re-hashear el hash cuando el cliente reenvía la respuesta de un GET).
        """
        # Separar campos many-to-many para manejarlos después
        groups = validated_data.pop("groups", None)
        user_permissions = validated_data.pop("user_permissions", None)
        # Solo cambiar contraseña si se envía un valor y NO es un hash ya almacenado
        password = validated_data.pop("password", None)
        if password and not _is_django_password_hash(password):
            instance.set_password(password)

        # Actualizar todos los demás campos (incluyendo is_active)
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        # Guardar la instancia primero para que los cambios se apliquen
        instance.save()

        # Actualizar campos many-to-many si se proporcionan
        if groups is not None:
            instance.groups.set(groups)
        if user_permissions is not None:
            instance.user_permissions.set(user_permissions)

        return instance


class LoginSerializer(serializers.Serializer):

    username = serializers.CharField()
    password = serializers.CharField()
    nit_empresa = serializers.CharField(required=False, allow_blank=True)

    def validate(self, data):
        # Si llega nit_empresa, validar que exista en SuscriptorEmpresa (BD default)
        nit_empresa = (data.get("nit_empresa") or "").strip()
        if nit_empresa:
            from ewoa.core.models.suscriptor import SuscriptorEmpresa

            empresa = (
                SuscriptorEmpresa.objects.using("default")
                .filter(nit__iexact=nit_empresa)
                .first()
            )
            if empresa:
                # Prefijar username/email con id de empresa para buscar al usuario (ej. jose -> 17_jose)
                prefix = f"{empresa.id}_"
                val = (data.get("username") or "").strip()
                if val:
                    data["username"] = f"{prefix}{val}"
            else:
                raise serializers.ValidationError(
                    {
                        "message": "La empresa con ese NIT no existe",
                        "errors": [
                            {
                                "code": "AUTH_004",
                                "message": "La empresa con ese NIT no existe",
                                "solution": "Verifique el NIT o contacte al administrador.",
                                "field": "nit_empresa",
                            }
                        ],
                    }
                )

        username = data.get("username", "").strip()
        password = data.get("password")

        # Validación de campos requeridos - este error sí puede ser específico
        if not username or not password:
            errors_list = []
            if not username:
                errors_list.append(
                    {
                        "code": "AUTH_002",
                        "message": "El campo username/email es obligatorio",
                        "solution": "",
                        "field": "username",
                    }
                )
            if not password:
                errors_list.append(
                    {
                        "code": "AUTH_002",
                        "message": "El campo contraseña es obligatorio",
                        "solution": "",
                        "field": "password",
                    }
                )
            raise serializers.ValidationError(
                {
                    "message": "Falta(n) dato(s) requerido(s)",
                    "errors": errors_list,
                }
            )

        # Mensaje genérico de error para no revelar información de seguridad
        # Esto previene enumeración de usuarios y otros ataques
        generic_error = {
            "message": "Credenciales inválidas",
            "errors": [
                {
                    "code": "AUTH_001",
                    "message": "Usuario o contraseña incorrectos",
                    "solution": "",
                    "field": None,
                }
            ],
        }

        # Política de autenticación: login únicamente por correo.
        try:
            validate_email(username)
        except DjangoValidationError:
            raise serializers.ValidationError(generic_error)

        # Buscar usuarios solo por email (all_objects: sin filtro por empresa del request).
        # Si no llega empresa explícita y el valor coincide con cuentas prefijadas por empresa
        # (ej. 37_correo@dominio.com), solo exigir selección cuando existan múltiples coincidencias.
        user_qs = User.all_objects.filter(is_deleted=False)
        candidates = user_qs.filter(Q(email__iexact=username))
        prefixed_candidates = User.all_objects.none()
        if not nit_empresa and not _email_lleva_prefijo_empresa(username):
            prefixed_candidates = user_qs.filter(Q(email__iendswith=f"_{username}"))

        # Si el usuario viene sin prefijo y solo existe una cuenta empresarial, resolverla en backend.
        if not candidates.exists() and prefixed_candidates.count() == 1:
            user = prefixed_candidates.first()
            if user:
                candidates = user_qs.filter(pk=user.pk)

        if candidates.count() > 1 or prefixed_candidates.count() > 1:
            # Endurecer flujo: solo informar "varias empresas" cuando la contraseña
            # sea válida para al menos una cuenta candidata. Si no, mantener error
            # genérico de credenciales inválidas.
            combined_users = list(candidates) + list(prefixed_candidates)
            unique_users_by_id = {
                u.id: u for u in combined_users if getattr(u, "id", None)
            }
            users_with_valid_password = [
                u
                for u in unique_users_by_id.values()
                if u.check_password(password) and u.is_active and u.empresa_id
            ]
            if not users_with_valid_password:
                raise serializers.ValidationError(generic_error)

            from ewoa.core.models.suscriptor import SuscriptorEmpresa

            empresa_ids = {
                u.empresa_id for u in users_with_valid_password if u.empresa_id
            }
            empresas = list(
                SuscriptorEmpresa.objects.using("default")
                .filter(id__in=empresa_ids)
                .values("id", "nit", "razon_social")
                .order_by("razon_social")
            )
            raise serializers.ValidationError(
                {
                    "message": "Debe seleccionar la empresa",
                    "errors": [
                        {
                            "code": "AUTH_005",
                            "message": "Este usuario está asociado a varias empresas",
                            "solution": "Seleccione la empresa en la pantalla de inicio de sesión.",
                            "field": "empresa",
                        }
                    ],
                    "empresas": empresas,
                }
            )

        if not candidates.exists():
            raise serializers.ValidationError(generic_error)
        user = candidates.first()
        # Verificar si el usuario está activo ANTES de verificar la contraseña
        # Si está inactivo, verificar primero si la contraseña es correcta
        if not user.is_active:
            # Verificar si la contraseña es correcta usando check_password
            if user.check_password(password):
                # Credenciales correctas pero usuario inactivo
                raise serializers.ValidationError(
                    {
                        "message": "Usuario inactivo",
                        "errors": [
                            {
                                "code": "AUTH_003",
                                "message": "El usuario está inactivo. Las credenciales son correctas pero la cuenta está desactivada.",
                                "solution": "Contacte al administrador para activar su cuenta.",
                                "field": None,
                            }
                        ],
                    }
                )
            else:
                # Usuario inactivo pero contraseña incorrecta - no revelamos que está inactivo
                raise serializers.ValidationError(generic_error)

        # Autenticar con username usando el backend personalizado
        # El backend EmailOrUsernameBackend acepta email o username
        authenticated_user = authenticate(
            request=None, username=user.username, password=password
        )
        if authenticated_user:
            data["user"] = authenticated_user
            return data
        else:
            # Verificar directamente si la contraseña es correcta
            # Esto ayuda a diagnosticar problemas con el backend
            if user.check_password(password):
                # La contraseña es correcta pero authenticate falló
                # Esto podría indicar un problema con el backend o con user_can_authenticate
                # Por seguridad, aún así lanzamos el error genérico
                raise serializers.ValidationError(generic_error)
            # Contraseña incorrecta - error genérico
            raise serializers.ValidationError(generic_error)


class ChangePasswordSerializer(serializers.Serializer):
    """
    Serializer para cambiar la contraseña de un usuario.
    """

    old_password = serializers.CharField(required=True, write_only=True)
    new_password = serializers.CharField(required=True, write_only=True)
    confirm_password = serializers.CharField(required=True, write_only=True)

    def validate(self, data):
        """
        Validar que las contraseñas coincidan y que la contraseña actual sea correcta.
        """
        if data["new_password"] != data["confirm_password"]:
            raise serializers.ValidationError(
                {
                    "message": "Las contraseñas nuevas no coinciden.",
                    "errors": [
                        {
                            "code": "USR_0012",
                            "message": "Las contraseñas nuevas no coinciden.",
                            "solution": "Escriba la misma contraseña en ambos campos nuevos.",
                            "field": "confirm_password",
                        }
                    ],
                }
            )

        user = self.context.get("user")
        if not user:
            raise serializers.ValidationError(
                {
                    "message": "Usuario no encontrado.",
                    "errors": [
                        {
                            "code": "USR_0013",
                            "message": "No se pudo identificar el usuario para cambiar la contraseña.",
                            "solution": "Cierre sesión e inicie sesión de nuevo.",
                            "field": None,
                        }
                    ],
                }
            )

        if not user.check_password(data["old_password"]):
            raise serializers.ValidationError(
                {
                    "message": "La contraseña actual es incorrecta.",
                    "errors": [
                        {
                            "code": "USR_0014",
                            "message": "La contraseña actual es incorrecta.",
                            "solution": "Verifique la contraseña actual e intente nuevamente.",
                            "field": "old_password",
                        }
                    ],
                }
            )

        return data


class ResetPasswordSerializer(serializers.Serializer):
    email = serializers.EmailField()

    def validate(self, data):
        email = data.get("email")
        if not email:
            raise serializers.ValidationError("El email es requerido.")
        return data


class LogAccesoSerializer(serializers.ModelSerializer):
    """Serializer para el modelo LogAcceso"""

    usuario_username = serializers.SerializerMethodField()
    usuario_email = serializers.SerializerMethodField()
    duracion_sesion_segundos = serializers.SerializerMethodField()

    class Meta:
        model = LogAcceso
        fields = [
            "id",
            "usuario",
            "usuario_username",
            "usuario_email",
            "inicio_sesion",
            "cierre_sesion",
            "user_agent",
            "ip_publica",
            "tipo_acceso",
            "metodo",
            "exitoso",
            "detalles_error",
            "duracion_sesion_segundos",
        ]
        read_only_fields = ["id", "inicio_sesion", "duracion_sesion_segundos"]

    def get_usuario_username(self, obj):
        if obj.usuario:
            return (
                getattr(obj.usuario, "username_sin_prefijo", obj.usuario.username) or ""
            )
        return ""

    def get_usuario_email(self, obj):
        if obj.usuario:
            return getattr(obj.usuario, "email_sin_prefijo", obj.usuario.email) or ""
        return ""

    def get_duracion_sesion_segundos(self, obj):
        """Calcula la duración de la sesión en segundos"""
        duracion = obj.duracion_sesion
        if duracion:
            return int(duracion.total_seconds())
        return 0


class LogAccesoCreateSerializer(serializers.ModelSerializer):
    """Serializer para crear logs de acceso"""

    class Meta:
        model = LogAcceso
        fields = [
            "usuario",
            "user_agent",
            "ip_publica",
            "tipo_acceso",
            "metodo",
            "exitoso",
            "detalles_error",
        ]


class InfoEmpresaUsuarioSerializer(serializers.Serializer):
    """Serializer para la información de empresa y usuario"""

    class InfoEmpresaSerializer(serializers.Serializer):
        nit = serializers.CharField()
        nombre = serializers.CharField()
        tipo_persona = serializers.CharField(required=False, allow_blank=True)
        logo = serializers.CharField(allow_blank=True, required=False)

    class InfoUsuarioSerializer(serializers.Serializer):
        nombre = serializers.CharField()
        email = serializers.EmailField()
        tipo = serializers.CharField()
        ultimo_acceso = serializers.DateTimeField()
        permisos = serializers.ListField(child=serializers.DictField(), required=False)
        favoritos = serializers.ListField(child=serializers.DictField(), required=False)

    info_empresa = InfoEmpresaSerializer()
    info_usuario = InfoUsuarioSerializer()


class UsuarioFavoritoSerializer(serializers.ModelSerializer):
    class Meta:
        model = UsuarioFavorito
        fields = "__all__"


class TutorialModuleUpdateSerializer(serializers.Serializer):
    module = serializers.ChoiceField(
        choices=["onboarding", "productos", "factura", "informes", "pos", "cxc"]
    )
    step_id = serializers.CharField(max_length=64, required=False, allow_blank=False)
    completed = serializers.BooleanField(required=False)
    product_id = serializers.IntegerField(required=False, allow_null=True)


class TutorialLegacyMigrationSerializer(serializers.Serializer):
    onboarding_prompt_views = serializers.IntegerField(required=False, min_value=0)
    legacy_first_login = serializers.JSONField(required=False)
    modules = serializers.DictField(required=False)
    onboarding = serializers.DictField(required=False)
    productos = serializers.DictField(required=False)
    factura = serializers.DictField(required=False)
    informes = serializers.DictField(required=False)
    pos = serializers.DictField(required=False)
    cxc = serializers.DictField(required=False)


class LogEstadisticaFuncionalidadSerializer(serializers.ModelSerializer):
    class Meta:
        model = LogEstadisticaFuncionalidad
        fields = "__all__"


class AccionSerializer(serializers.Serializer):
    """Serializer para acciones de permisos"""

    id = serializers.IntegerField()
    name = serializers.CharField()
    codename = serializers.CharField()
    nombre_espanol = serializers.CharField()


class ModeloSerializer(serializers.Serializer):
    """Serializer para modelos"""

    nombre = serializers.CharField()
    acciones = AccionSerializer(many=True)


class CategoriaSerializer(serializers.Serializer):
    """Serializer para categorías"""

    nombre = serializers.CharField()
    app_label = serializers.CharField()
    modelos = ModeloSerializer(many=True)


class PermissionHierarchySerializer(serializers.Serializer):
    """Serializer para estructura jerárquica de permisos"""

    apps = CategoriaSerializer(many=True)


class GroupHierarchySerializer(serializers.Serializer):
    """Serializer para mostrar grupos con permisos en estructura jerárquica"""

    id = serializers.IntegerField()
    name = serializers.CharField()
    permissions = PermissionHierarchySerializer()
