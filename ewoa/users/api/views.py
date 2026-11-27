import json
import logging
import urllib.parse
import urllib.request
import uuid
from datetime import timedelta

import requests as http_requests
from django.conf import settings
from django.contrib.auth import get_user_model, login, logout
from django.contrib.auth.models import Group, Permission
from django.contrib.sessions.backends.db import SessionStore
from django.contrib.sessions.models import Session
from django.db import (
    IntegrityError,
    close_old_connections,
    connections,
    models,
    transaction,
)
from django.db.models import Case, IntegerField, Q, Value, When
from django.db.utils import ProgrammingError
from django.http import FileResponse, JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import ensure_csrf_cookie
from django_filters import rest_framework as rf_filters
from google.auth.transport import requests
from google.oauth2 import id_token
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import APIException, NotFound, ValidationError
from rest_framework.filters import OrderingFilter
from rest_framework.mixins import ListModelMixin, RetrieveModelMixin, UpdateModelMixin
from rest_framework.pagination import PageNumberPagination
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny, DjangoModelPermissions, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.viewsets import GenericViewSet

from ewoa.audit.utils import create_log_manual
from ewoa.core.middleware import set_current_user
from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.core.permissions.plan_permissions import (
    PlanActivoPermission,
    RequireCanCreateUserPermission,
)
from ewoa.core.utils.exporter_excel_pdf import (
    ExportarColumnaProp,
    exportar_desde_request,
)
from ewoa.core.utils.validators import handle_errors
from ewoa.importer.models.core import ImportarUser
from ewoa.users.api.serializers import (
    AllUsersSerializer,
    ChangePasswordSerializer,
    GroupHierarchySerializer,
    GroupSerializer,
    LogAccesoSerializer,
    LogEstadisticaFuncionalidadSerializer,
    LoginSerializer,
    PermissionHierarchySerializer,
    PermissionSerializer,
    ResetPasswordSerializer,
    UserCreateSerializer,
    UserReadSerializer,
    UserSerializer,
    UsuarioFavoritoSerializer,
)
from ewoa.users.exceptions import (
    GoogleAuthenticationError,
    GoogleTokenError,
    MissingRequiredDataError,
    UserAccessDeniedError,
    UserAdminDeleteError,
    UserAlreadyExistsError,
    UserInactivoError,
    UserNotFoundError,
    UserNotRegisteredError,
    UserSelfDeleteError,
    UserUpdateError,
)
from ewoa.users.models import (
    AppLabelEspanol,
    LogAcceso,
    LogEstadisticaFuncionalidad,
    ModeloEspanol,
    UsuarioFavorito,
)
from ewoa.users.restablecer_pass import (
    HORAS_VIGENCIA_ENLACE_RESTABLECIMIENTO,
    RestablecerPass,
    RestablecerPassChoices,
)
from ewoa.users.services.user_role_service import (
    ROLE_GROUP_NAMES,
    UserRoleType,
    ensure_default_role_groups,
)
from ewoa.users.session_revocation import (
    DEFAULT_SESSION_REVOKED_DETAIL,
    SESSION_REVOKED_SESSION_KEY,
)
from ewoa.users.utils import ordenar_permisos_jerarquia, sync_user_to_company_db

User = get_user_model()
logger = logging.getLogger(__name__)


def _table_exists_on_queryset(queryset, table_name: str) -> bool:
    """
    Verifica si existe la tabla física en el alias de BD que usa el queryset.
    """
    alias = queryset.db
    with connections[alias].cursor() as cursor:
        tables = connections[alias].introspection.table_names(cursor)
    return table_name in tables


class CustomPageNumberPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100


def _capitalizar_palabras(nombre):
    palabras = nombre.split()
    return " ".join(palabra.capitalize() for palabra in palabras)


def _punto_corte_nombre(nombre_lower, inicio):
    """
    Índice donde conviene cortar el nombre, o None.
    """
    mejor_punto = None
    mejor_score = 0
    fin = min(inicio + 8, len(nombre_lower) + 1)
    for indice in range(inicio + 4, fin):
        if indice >= len(nombre_lower):
            continue
        score = 0
        consonante = nombre_lower[indice - 1] not in "aeiou"
        vocal = nombre_lower[indice] in "aeiou"
        if consonante and vocal:
            score += 2
        if 4 <= (indice - inicio) <= 7:
            score += 1
        if score > mejor_score:
            mejor_score = score
            mejor_punto = indice
    if mejor_punto and mejor_score >= 2:
        return mejor_punto
    return None


def _partir_nombre_modelo(nombre_lower):
    palabras = []
    indice = 0
    while indice < len(nombre_lower):
        punto = _punto_corte_nombre(nombre_lower, indice)
        if punto:
            palabras.append(nombre_lower[indice:punto])
            indice = punto
        else:
            palabras.append(nombre_lower[indice:])
            break
    return palabras


def _nombre_verbose_modelo(app_label, modelo):
    from django.contrib.contenttypes.models import ContentType

    try:
        content_type = ContentType.objects.get(app_label=app_label, model=modelo)
        modelo_class = content_type.model_class()
        if not modelo_class or not hasattr(modelo_class, "_meta"):
            return None
        nombre = str(modelo_class._meta.verbose_name)
        if nombre and nombre.strip() and nombre.lower() != modelo.lower():
            return _capitalizar_palabras(nombre)
    except Exception as exc:
        logging.getLogger(__name__).debug(
            "Error obteniendo verbose_name para %s.%s: %s",
            app_label,
            modelo,
            exc,
        )
    return None


def _nombre_modelo_espanol(app_label, modelo):
    try:
        modelo_traducido = ModeloEspanol.objects.filter(
            app_label=app_label, modelo=modelo
        ).first()
        if modelo_traducido and modelo_traducido.nombre_espanol:
            return _capitalizar_palabras(modelo_traducido.nombre_espanol)
    except Exception:
        return None
    return None


_PREFIJOS_ACCION_PERMISO = (
    "Puede Crear ",
    "Puede Ver ",
    "Puede Actualizar ",
    "Puede Eliminar ",
    "Puede Leer ",
    "Puede Escribir ",
)


def _nombre_desde_permiso(modelo):
    permiso = Permission.objects.filter(content_type__model=modelo).first()
    if not permiso or not hasattr(permiso, "traduccion_espanol"):
        return None
    nombre_completo = permiso.traduccion_espanol.nombre_espanol
    for prefijo in _PREFIJOS_ACCION_PERMISO:
        if nombre_completo.startswith(prefijo):
            return _capitalizar_palabras(nombre_completo[len(prefijo) :])
    return None


class AppLabelTranslationMixin:
    """
    Mixin para compartir traducciones de app labels entre ViewSets.
    """

    def _traducir_app_label(self, app_label):
        """
        Usa las traducciones persistentes de app labels.
        """
        try:
            app_label_traducido = AppLabelEspanol.objects.filter(
                app_label=app_label
            ).first()
            if app_label_traducido and app_label_traducido.nombre_espanol:
                # Asegurar que la primera letra esté en mayúscula
                nombre = app_label_traducido.nombre_espanol
                return nombre[0].upper() + nombre[1:] if len(nombre) > 0 else nombre
        except Exception:
            pass

        # Fallback: diccionario hardcodeado para compatibilidad
        # common siempre es "Tablas"
        if app_label.lower() == "common":
            return "Tablas"
        elif app_label.lower() == "core":
            return "Principal"

        traducciones = {
            "auth": "Autenticación",
            "contenttypes": "Tipos de Contenido",
            "admin": "Administración",
            "sessions": "Sesiones",
            "users": "Usuarios",
            "core": "Principal",
            "pedidos": "Pedidos",
            "produccion": "Producción",
            "inventory": "Inventario",
            "customers": "Clientes",
        }
        resultado = traducciones.get(app_label, app_label.title())
        # Asegurar que la primera letra esté en mayúscula
        return resultado[0].upper() + resultado[1:] if len(resultado) > 0 else resultado

    def _separar_palabras_modelo(self, nombre_modelo):
        """Separa las palabras de un nombre de modelo técnico.

        Ejemplo: 'configuraciongeneral' -> 'configuracion general'
        """
        import re

        palabras = re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?=[A-Z]|$)", nombre_modelo)
        if len(palabras) > 1:
            return " ".join(palabras).lower()

        nombre_lower = nombre_modelo.lower()
        if len(nombre_lower) < 8:
            return nombre_lower

        palabras_separadas = _partir_nombre_modelo(nombre_lower)
        resultado = " ".join(palabras_separadas)
        if len(palabras_separadas) > 1:
            return resultado
        return nombre_lower

    def _traducir_modelo(self, modelo, app_label=None):
        """
        Usa las traducciones persistentes de modelos.
        """
        if app_label:
            nombre = _nombre_verbose_modelo(app_label, modelo)
            if nombre:
                return nombre
            nombre = _nombre_modelo_espanol(app_label, modelo)
            if nombre:
                return nombre

        nombre = _nombre_desde_permiso(modelo)
        if nombre:
            return nombre

        nombre_separado = self._separar_palabras_modelo(modelo)
        if nombre_separado.split():
            return _capitalizar_palabras(nombre_separado)
        return modelo.capitalize()


class GroupViewSet(AppLabelTranslationMixin, viewsets.ModelViewSet):
    queryset = Group.objects.all()
    serializer_class = GroupSerializer
    permission_classes = [DjangoModelPermissions]

    def _procesar_permisos_jerarquia(self, permisos):
        """
        Método compartido para procesar permisos en estructura jerárquica.
        """
        apps_data = {}

        for permiso in permisos:
            app_label = permiso.content_type.app_label
            modelo = permiso.content_type.model
            nombre_espanol = (
                permiso.traduccion_espanol.nombre_espanol
                if hasattr(permiso, "traduccion_espanol")
                else permiso.name
            )

            if app_label not in apps_data:
                apps_data[app_label] = {
                    "nombre": self._traducir_app_label(app_label),
                    "app_label": app_label,
                    "modelos": {},
                }
            if modelo not in apps_data[app_label]["modelos"]:
                apps_data[app_label]["modelos"][modelo] = {
                    "nombre": self._traducir_modelo(modelo, app_label=app_label),
                    "acciones": [],
                }
            apps_data[app_label]["modelos"][modelo]["acciones"].append(
                {
                    "id": permiso.id,
                    "name": permiso.name,
                    "codename": permiso.codename,
                    "nombre_espanol": nombre_espanol,
                }
            )

        # Convertir a lista y ordenar usando la función utilitaria
        return ordenar_permisos_jerarquia(apps_data)

    @action(detail=False, methods=["GET"], url_path="role-groups")
    def role_groups(self, request):
        """
        Devuelve los grupos de negocio para asignación de tipo de usuario.
        """
        ensure_default_role_groups()
        groups_map = {
            g.name.lower(): g
            for g in Group.objects.filter(
                name__in=[
                    ROLE_GROUP_NAMES[UserRoleType.ADMINISTRADOR],
                    ROLE_GROUP_NAMES[UserRoleType.ESTANDAR],
                ]
            )
        }
        data = [
            {
                "role_type": UserRoleType.ADMINISTRADOR,
                "group_id": groups_map[
                    ROLE_GROUP_NAMES[UserRoleType.ADMINISTRADOR].lower()
                ].id,
                "group_name": ROLE_GROUP_NAMES[UserRoleType.ADMINISTRADOR],
            },
            {
                "role_type": UserRoleType.ESTANDAR,
                "group_id": groups_map[
                    ROLE_GROUP_NAMES[UserRoleType.ESTANDAR].lower()
                ].id,
                "group_name": ROLE_GROUP_NAMES[UserRoleType.ESTANDAR],
            },
            {
                "role_type": UserRoleType.PERSONALIZADO,
                "group_id": None,
                "group_name": None,
            },
        ]
        return Response(data)

    @action(detail=False, methods=["GET"], url_path="hierarchy")
    def hierarchy(self, request):
        """
        Endpoint para obtener grupos con permisos en estructura jerárquica.
        """
        grupos = self.get_queryset()
        grupos_data = []

        for grupo in grupos:
            permisos = grupo.permissions.all().select_related(
                "content_type", "traduccion_espanol"
            )
            apps_list = self._procesar_permisos_jerarquia(permisos)

            grupo_data = {
                "id": grupo.id,
                "name": grupo.name,
                "permissions": {"apps": apps_list},
            }
            grupos_data.append(grupo_data)

        serializer = GroupHierarchySerializer(grupos_data, many=True)
        return Response(serializer.data)

    @action(detail=True, methods=["GET"], url_path="hierarchy")
    def hierarchy_detail(self, request, pk=None):
        """
        Endpoint para obtener un grupo específico con permisos en estructura jerárquica.
        """
        grupo = self.get_object()
        permisos = grupo.permissions.all().select_related(
            "content_type", "traduccion_espanol"
        )
        apps_list = self._procesar_permisos_jerarquia(permisos)

        grupo_data = {
            "id": grupo.id,
            "name": grupo.name,
            "permissions": {"apps": apps_list},
        }

        serializer = GroupHierarchySerializer(grupo_data)
        return Response(serializer.data)


class PermissionViewSet(AppLabelTranslationMixin, viewsets.ModelViewSet):
    serializer_class = PermissionSerializer
    queryset = Permission.objects.all().select_related(
        "content_type", "traduccion_espanol"
    )
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination

    def get_queryset(self):
        """
        Revisar si viene campo buscar para filtrar por nombre.
        """
        if not hasattr(self, "_logged_this_request"):
            LogEstadisticaFuncionalidad.sumar_contador(self.request)
            self._logged_this_request = True

        queryset = super().get_queryset()
        search = self.request.query_params.get("search", None)

        ids_param = self.request.query_params.get("ids", "")
        ids = ids_param.split(",") if ids_param else []

        try:
            ids = [int(id) for id in ids]
        except ValueError:
            ids = []

        if search:
            queryset = queryset.filter(name__icontains=search)

        if ids:
            queryset = queryset.annotate(
                priority=Case(
                    *[When(id=id, then=Value(index)) for index, id in enumerate(ids)],
                    default=Value(len(ids)),
                    output_field=IntegerField(),
                )
            ).order_by("priority")

        return queryset

    @action(detail=False, methods=["GET"], url_path="hierarchy")
    def hierarchy(self, request):
        """Endpoint para obtener permisos en estructura jerárquica.

        Parámetros de query:
            exclude_apps: Lista separada por comas de app_labels a excluir.
                          Ejemplo: ?exclude_apps=account,admin,sessions
            exclude_models: Lista separada por comas de modelos a excluir en formato
                           app_label.modelo o solo modelo.
                           Ejemplo: ?exclude_models=users.logacceso,users.logestadisticafuncionalidad
                           o ?exclude_models=logacceso (excluye de todas las apps)
        """
        # Obtener apps a excluir del parámetro de query
        exclude_apps_param = request.query_params.get("exclude_apps", "")
        exclude_apps = [
            app_label.strip().lower()
            for app_label in exclude_apps_param.split(",")
            if app_label.strip()
        ]

        # Obtener modelos a excluir del parámetro de query
        exclude_models_param = request.query_params.get("exclude_models", "")
        exclude_models = {}
        for model_spec in exclude_models_param.split(","):
            model_spec = model_spec.strip()
            if not model_spec:
                continue
            # Formato: app_label.modelo o solo modelo
            if "." in model_spec:
                app_label, modelo = model_spec.split(".", 1)
                app_label = app_label.strip().lower()
                modelo = modelo.strip().lower()
                if app_label not in exclude_models:
                    exclude_models[app_label] = set()
                exclude_models[app_label].add(modelo)
            else:
                # Si no tiene punto, excluir ese modelo de todas las apps
                modelo = model_spec.lower()
                exclude_models["*"] = exclude_models.get("*", set())
                exclude_models["*"].add(modelo)

        permisos = Permission.objects.all().select_related(
            "content_type", "traduccion_espanol"
        )

        # Estructura para organizar los permisos
        apps_data = {}

        for permiso in permisos:
            app_label = permiso.content_type.app_label

            # Excluir apps si están en la lista de exclusión
            if app_label.lower() in exclude_apps:
                continue

            modelo = permiso.content_type.model
            app_label_lower = app_label.lower()
            modelo_lower = modelo.lower()

            # Excluir modelos si están en la lista de exclusión
            should_exclude = False
            # Verificar exclusión específica por app.modelo
            if app_label_lower in exclude_models:
                if modelo_lower in exclude_models[app_label_lower]:
                    should_exclude = True
            # Verificar exclusión global (modelo en todas las apps)
            if "*" in exclude_models:
                if modelo_lower in exclude_models["*"]:
                    should_exclude = True

            if should_exclude:
                continue

            # Obtener nombre en español del permiso (ya traducido)
            nombre_espanol = (
                permiso.traduccion_espanol.nombre_espanol
                if hasattr(permiso, "traduccion_espanol")
                else permiso.name
            )

            # Organizar en estructura jerárquica
            if app_label not in apps_data:
                apps_data[app_label] = {
                    "nombre": self._traducir_app_label(app_label),
                    "app_label": app_label,
                    "modelos": {},
                }

            if modelo not in apps_data[app_label]["modelos"]:
                apps_data[app_label]["modelos"][modelo] = {
                    "nombre": self._traducir_modelo(modelo, app_label=app_label),
                    "acciones": [],
                }

            # Añadir acción
            apps_data[app_label]["modelos"][modelo]["acciones"].append(
                {
                    "id": permiso.id,
                    "name": permiso.name,
                    "codename": permiso.codename,
                    "nombre_espanol": nombre_espanol,
                }
            )

        # Convertir a lista y ordenar
        apps_list = ordenar_permisos_jerarquia(apps_data)

        data = {"apps": apps_list}
        serializer = PermissionHierarchySerializer(data)
        return Response(serializer.data)


class UserViewSet(RetrieveModelMixin, ListModelMixin, UpdateModelMixin, GenericViewSet):
    serializer_class = UserSerializer
    queryset = User.objects.all()
    lookup_field = "username"

    def get_queryset(self, *args, **kwargs):
        return self.queryset.filter(id=self.request.user.id)

    @action(detail=False, methods=["GET"])
    def me(self, request):
        user = request.user
        user_serializer = UserSerializer(user, context={"request": request})
        data = dict(user_serializer.data)
        if getattr(user, "empresa_id", None) and data.get("empresa"):
            from ewoa.core.services.plan_session import sync_user_plan_session

            sync_user_plan_session(request, data["empresa"])
            request.session.modified = True
            try:
                from ewoa.core.services.company_db_resolver import get_company_db_name
                from ewoa.inventory.services.folio_resumen_service import (
                    obtener_avisos_folios,
                    obtener_totales_folios,
                )

                db_name = get_company_db_name(user.empresa_id) or "default"
                totales = obtener_totales_folios(db_name)
                data["tiene_folios"] = totales.folios_disponibles > 0
                data["folios_disponibles"] = totales.folios_disponibles
                data["avisos_folios"] = obtener_avisos_folios(db_name)
            except Exception:
                data["avisos_folios"] = []
                if "tiene_folios" not in data:
                    data["tiene_folios"] = True
                if "folios_disponibles" not in data:
                    data["folios_disponibles"] = 0
        if "tiene_folios" not in data:
            data["tiene_folios"] = True
        if "folios_disponibles" not in data:
            data["folios_disponibles"] = 0
        data["datos_empresa_faclatam"] = _obtener_datos_empresa_faclatam(user)
        data["empresas_disponibles"] = _obtener_empresas_disponibles_para_usuario(user)
        try:
            from ewoa.common.services.parametrizacion_dashboard_service import (
                ParametrizacionDashboardService,
            )

            ParametrizacionDashboardService.agregar_a_payload_usuario(data)
        except Exception:
            from ewoa.common.constants.dashboard_widgets import (
                mapa_visibilidad_por_defecto,
            )

            data["dashboard_widgets"] = mapa_visibilidad_por_defecto()
        return Response(data)


def _errores_campos_reenvio(serializer_errors):
    errors = {}
    for field, field_errors in serializer_errors.items():
        errors[field] = [
            {
                "code": "USR_0003",
                "message": str(err),
                "solution": (f"Proporcione un valor válido para el campo {field}"),
            }
            for err in field_errors
        ]
    return errors


def _actualizar_email_reenvio(view, request, user, raw_email):
    email_actual = view._email_base_from_user_email(user.email or "")
    if not raw_email or raw_email == email_actual:
        return user
    serializer = UserCreateSerializer(
        user,
        data={"email": raw_email},
        partial=True,
        context={"request": request},
    )
    if serializer.is_valid():
        return serializer.save()
    return UserUpdateError().get_response(_errores_campos_reenvio(serializer.errors))


def _copiar_password_correo_existente(view, user, email_base):
    existente = view._get_existing_user_by_email_base(email_base)
    if not existente or existente.id == user.id:
        return
    user.password = existente.password
    user.save(update_fields=["password"])
    sync_user_to_company_db(user)


def _mensaje_error_campo(error):
    if isinstance(error, str):
        return str(error)
    return "Se debe proporcionar un valor válido."


def _errores_update_usuario(serializer):
    errors = {}
    for field, field_errors in serializer.errors.items():
        errors[field] = [
            {
                "code": "USR_0003",
                "message": _mensaje_error_campo(error),
                "solution": (f"Proporcione un valor válido para el campo {field}"),
            }
            for error in field_errors
        ]
    return errors


def _email_ya_usado(email, instance):
    if not email or email == instance.email:
        return False
    return User.objects.filter(email=email).exclude(id=instance.id).exists()


def _bloquear_borrado_unico_admin(instance):
    if not instance.is_superuser:
        return
    total_admins = User.objects.filter(is_superuser=True).count()
    if total_admins <= 1:
        raise UserAdminDeleteError()


def _soft_delete_usuario_empresa(instance, user_id):
    if not getattr(instance, "empresa_id", None):
        return
    db_name = f"empresa_{instance.empresa_id}"
    if db_name not in settings.DATABASES:
        return
    try:
        User.all_objects.using(db_name).filter(id=user_id).update(
            is_deleted=True,
            is_active=False,
        )
    except Exception:
        logging.getLogger(__name__).warning(
            "No se pudo soft-delete usuario %s en BD empresa %s; "
            "se continúa en default.",
            user_id,
            db_name,
            exc_info=True,
        )


class AllUsersViewSet(viewsets.ModelViewSet):
    serializer_class = AllUsersSerializer
    import_model = ImportarUser
    permission_classes = [DjangoModelPermissions]
    queryset = (
        User.objects.all()
    )  # Definir queryset para que el exception_handler pueda detectar el modelo

    @staticmethod
    def _email_base_already_exists(email_base: str) -> bool:
        """Valida si ya existe el email lógico (sin prefijo empresa_) en BD default.

        Ejemplo: para "dosorio@oceanicsa.com" detecta "15_dosorio@oceanicsa.com".
        """
        email_base_norm = (email_base or "").strip().lower()
        if not email_base_norm:
            return False
        # Solo cuenta usuarios no eliminados lógicamente.
        # all_objects: sin filtro por empresa (UserManager filtra por empresa del request).
        return User.all_objects.filter(
            Q(email__iexact=email_base_norm)
            | Q(email__iendswith="_" + email_base_norm),
            is_deleted=False,
        ).exists()

    @staticmethod
    def _get_existing_user_by_email_base(email_base: str):
        """
        Obtiene un usuario existente por correo base (sin prefijo empresa_).
        """
        email_base_norm = (email_base or "").strip().lower()
        if not email_base_norm:
            return None
        return (
            User.all_objects.filter(
                Q(email__iexact=email_base_norm)
                | Q(email__iendswith="_" + email_base_norm),
                is_deleted=False,
            )
            .order_by("id")
            .first()
        )

    @staticmethod
    def _email_base_from_user_email(email_value: str) -> str:
        """
        Obtiene el correo base removiendo prefijo empresa_ si existe.
        """
        current = (email_value or "").strip().lower()
        if "_" in current:
            return current.split("_", 1)[1]
        return current

    @staticmethod
    def _propagate_password_hash_to_same_email_users(user):
        from ewoa.users.services.password_sync_service import (
            propagar_password_hash_mismo_correo,
        )

        propagar_password_hash_mismo_correo(user)

    @staticmethod
    def _create_reset_token_for_user(
        user, *, es_activacion_inicial: bool = True
    ) -> str:
        """
        Crea token de restablecimiento y retorna la URL frontend.
        """
        from ewoa.users.services.estado_acceso_usuario_service import (
            cancelar_tokens_activacion_pendientes,
        )

        if es_activacion_inicial:
            cancelar_tokens_activacion_pendientes(user)
        token = str(uuid.uuid4())
        expiracion = timezone.now() + timedelta(
            hours=HORAS_VIGENCIA_ENLACE_RESTABLECIMIENTO
        )
        RestablecerPass.objects.using("default").create(
            user=user,
            token=token,
            expiracion=expiracion,
            es_activacion_inicial=es_activacion_inicial,
        )
        return f"{AllUsersViewSet._login_platform_url()}/reset-password/{token}"

    @staticmethod
    def _login_platform_url() -> str:
        return "https://oceanicunno.com"

    @staticmethod
    def _build_welcome_email_existing_user(
        *, nombre_usuario: str, empresa: str, correo: str, login_url: str
    ) -> tuple[str, str]:
        """
        Usuario invitado que YA tiene cuenta en Unno.
        """
        cuerpo = (
            f"Hola {nombre_usuario},\n\n"
            "Te damos la bienvenida a Unno ERP de Oceanic Software Empresarial.\n\n"
            "Has sido vinculado a la empresa:\n\n"
            f"{empresa}\n\n"
            "Datos de acceso\n"
            f"Correo: {correo}\n\n\n"
            "Puedes ingresar a la plataforma desde aquí:\n\n"
            f"{login_url}\n\n"
            "Usa la misma contraseña que ya utilizas actualmente en Unno.\n\n"
            "Si no reconoces esta invitación, por favor comunícate con el "
            "administrador de tu empresa.\n\n"
            "Saludos,\n"
            "Equipo Unno ERP\n"
            "Oceanic Software Empresarial"
        )
        return "Bienvenido a Unno ERP", cuerpo

    @staticmethod
    def _build_welcome_email_new_user(
        *,
        nombre_usuario: str,
        empresa: str,
        correo: str,
        reset_url: str,
    ) -> tuple[str, str]:
        """
        Usuario nuevo en el ERP (primer acceso; enlace de activación 4 h).
        """
        cuerpo = (
            f"Hola {nombre_usuario},\n\n"
            "Te damos la bienvenida a Unno ERP de Oceanic Software Empresarial.\n\n"
            "Tu usuario fue creado para la empresa:\n\n"
            f"{empresa}\n\n"
            "Datos de acceso\n"
            f"Correo: {correo}\n\n\n"
            "Para activar tu cuenta y crear tu contraseña, ingresa al siguiente enlace:\n\n"
            f"{reset_url}\n\n"
            f"Este enlace estará disponible durante las próximas "
            f"{HORAS_VIGENCIA_ENLACE_RESTABLECIMIENTO} horas.\n\n"
            "Una vez configures tu contraseña podrás acceder normalmente a la plataforma.\n\n"
            "Si no reconoces esta creación de usuario, por favor contacta al "
            "administrador de tu empresa.\n\n"
            "Saludos,\n"
            "Equipo Unno ERP\n"
            "Oceanic Software Empresarial"
        )
        return "Bienvenido a Unno ERP", cuerpo

    def _send_welcome_email(
        self,
        *,
        email_base: str,
        username_visible: str,
        empresa_nombre: str,
        include_reset_link: bool,
        user,
    ) -> None:
        """
        Envía correo de bienvenida según usuario nuevo o ya existente en Unno.
        """
        login_url = self._login_platform_url()
        nombre_usuario = (username_visible or email_base.split("@")[0]).strip()

        from ewoa.common.services.bienvenida_usuario_email import (
            enviar_bienvenida_usuario,
        )

        reset_url = ""
        if include_reset_link:
            reset_url = self._create_reset_token_for_user(user)

        enviar_bienvenida_usuario(
            email=email_base,
            nombre_usuario=nombre_usuario,
            empresa=empresa_nombre,
            correo=email_base,
            include_reset_link=include_reset_link,
            reset_url=reset_url,
            login_url=login_url,
        )

    def get_permissions(self):
        perms = list(super().get_permissions())
        if self.action == "create":
            perms.extend([PlanActivoPermission(), RequireCanCreateUserPermission()])
        return perms

    # Usar el manager que filtra por empresa para seguridad
    def get_queryset(self):

        if not hasattr(self, "_logged_this_request"):
            LogEstadisticaFuncionalidad.sumar_contador(self.request)
            self._logged_this_request = True

        # Si el usuario no es admin, solo puede ver su propio usuario
        user = self.request.user
        if not (user.is_superuser or user.is_staff):
            return User.objects.filter(id=user.id).order_by("id")

        queryset = User.objects.all()

        # Solo usuarios de la misma empresa cuando el usuario tiene empresa asignada
        if hasattr(user, "empresa") and user.empresa_id:
            queryset = queryset.filter(empresa_id=user.empresa_id)

        tipo_usuario = self.request.query_params.get("is_superuser", "todos").lower()
        if tipo_usuario == "false":
            queryset = queryset.filter(is_superuser=False)
        elif tipo_usuario == "true":
            queryset = queryset.filter(is_superuser=True)

        # Por defecto solo mostrar usuarios activos
        # is_active puede ser: "true" (solo activos), "false" (solo inactivos), "all" (todos)
        is_active_param = self.request.query_params.get("is_active", "true").lower()
        if is_active_param == "false":
            queryset = queryset.filter(is_active=False)
        elif is_active_param == "all" or is_active_param == "todos":
            # Mostrar todos (activos e inactivos) - no aplicar filtro
            pass
        else:
            # Por defecto: solo usuarios activos
            queryset = queryset.filter(is_active=True)

        from ewoa.users.services.global_empresa_access_service import (
            q_excluir_cuentas_servicio_global,
        )

        queryset = queryset.exclude(q_excluir_cuentas_servicio_global())

        nombre = self.request.query_params.get("nombre", "").strip()
        if len(nombre) >= 3:
            queryset = queryset.filter(
                Q(first_name__icontains=nombre)
                | Q(last_name__icontains=nombre)
                | Q(name__icontains=nombre)
            )

        email = self.request.query_params.get("email", "").strip()
        if len(email) >= 3:
            queryset = queryset.filter(email__icontains=email)

        search = self.request.query_params.get("search", "").strip()
        if search:
            queryset = queryset.filter(
                Q(username__icontains=search)
                | Q(email__icontains=search)
                | Q(first_name__icontains=search)
                | Q(last_name__icontains=search)
                | Q(name__icontains=search)
            )

        return queryset.order_by("id")

    def get_object(self):
        """
        Sobrescribe get_object para que en operaciones de detalle (retrieve, update,
        destroy) pueda obtener usuarios inactivos también, y solo de la misma empresa.
        """
        lookup_url_kwarg = self.lookup_url_kwarg or self.lookup_field
        lookup_value = self.kwargs[lookup_url_kwarg]

        # En detalle no debemos depender de filtros de listado (is_active, search, etc.),
        # porque pueden ocultar el registro a actualizar/eliminar.
        request_user = self.request.user
        if not (request_user.is_superuser or request_user.is_staff):
            queryset = User.objects.filter(id=request_user.id)
        else:
            queryset = User.objects.all()
            if getattr(request_user, "empresa_id", None):
                queryset = queryset.filter(empresa_id=request_user.empresa_id)

        filter_kwargs = {self.lookup_field: lookup_value}
        obj = get_object_or_404(queryset, **filter_kwargs)
        # Verificar permisos
        self.check_object_permissions(self.request, obj)
        return obj

    @action(
        detail=True,
        methods=["POST"],
        url_path="set_password",
        permission_classes=[IsAuthenticated],
    )
    def set_password(self, request, pk=None):

        user = self.get_object()
        # Regla de seguridad: solo el mismo usuario puede cambiar su contraseña
        # a través de este endpoint.
        if request.user.id != user.id:
            return Response(
                {
                    "message": "No se permite cambiar la contraseña de otro usuario",
                    "errors": [
                        {
                            "code": "USR_0011",
                            "message": "Solo puede cambiar su propia contraseña",
                            "solution": (
                                "Inicie sesión con la cuenta cuyo acceso desea modificar"
                            ),
                            "field": "password",
                        }
                    ],
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = ChangePasswordSerializer(
            data=request.data, context={"request": request, "user": user}
        )
        if serializer.is_valid():
            try:
                user.set_password(serializer.validated_data["new_password"])
                user.save()

                try:
                    self._propagate_password_hash_to_same_email_users(user)
                except Exception:
                    logger.warning(
                        "No se pudo sincronizar el cambio de contraseña del usuario %s "
                        "(o sus duplicados por correo base) en la BD de empresa",
                        getattr(user, "username", user.pk),
                        exc_info=True,
                    )

                create_log_manual(
                    request=request,
                    action_description=f"Cambio de contraseña para usuario {getattr(user, 'username_sin_prefijo', user.username)} (ID: {user.id})",
                    additional_data={
                        "tipo_accion": "cambio_contraseña",
                        "user_id": user.id,
                        "username": getattr(
                            user, "username_sin_prefijo", user.username
                        ),
                        "cambiado_por": getattr(
                            request.user, "username_sin_prefijo", request.user.username
                        ),
                    },
                )
                return Response(
                    {
                        "message": f"Contraseña cambiada exitosamente para el usuario {getattr(user, 'username_sin_prefijo', user.username)}"
                    },
                    status=status.HTTP_200_OK,
                )
            except Exception:
                return Response(
                    {"error": "Error interno del servidor"},
                    status=status.HTTP_500_INTERNAL_SERVER_ERROR,
                )
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    @action(
        detail=True,
        methods=["POST"],
        url_path="reenviar-correo-activacion",
        permission_classes=[DjangoModelPermissions],
    )
    def reenviar_correo_activacion(self, request, pk=None):
        """
        Reenvía correo de bienvenida/activación; opcionalmente actualiza el correo.
        """
        from ewoa.users.services.estado_acceso_usuario_service import (
            email_base_from_user_email,
            incluye_enlace_activacion_para_usuario,
            resolve_estado_acceso_usuario,
        )
        from ewoa.users.utils import sync_user_to_company_db

        from ewoa.users.on_prem_permissions import tiene_permiso_usuario

        if not tiene_permiso_usuario(request.user, "users.change_user"):
            raise UserAccessDeniedError()

        user = self.get_object()
        estado_previo = resolve_estado_acceso_usuario(user)
        if not estado_previo.get("puede_reenviar_activacion"):
            return Response(
                {
                    "message": "Este usuario no requiere reenvío de correo de activación.",
                    "errors": [
                        {
                            "code": "USR_REENVIO_NO_APLICA",
                            "message": "Solo aplica a usuarios que aún no han ingresado.",
                            "solution": "Verifique el estado de acceso del usuario.",
                        }
                    ],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        raw_email = (request.data.get("email") or "").strip().lower()
        actualizado = _actualizar_email_reenvio(self, request, user, raw_email)
        if isinstance(actualizado, Response):
            return actualizado
        user = actualizado

        email_base = email_base_from_user_email(user.email or "")
        if not email_base:
            return Response(
                {"message": "El usuario no tiene un correo válido."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        _copiar_password_correo_existente(self, user, email_base)

        empresa_nombre = (
            getattr(getattr(user, "empresa", None), "razon_social", None)
            or "Sin empresa"
        )
        try:
            self._send_welcome_email(
                email_base=email_base,
                username_visible=getattr(user, "username_sin_prefijo", user.username),
                empresa_nombre=empresa_nombre,
                include_reset_link=incluye_enlace_activacion_para_usuario(user),
                user=user,
            )
        except Exception as mail_err:
            logger.warning(
                "No se pudo reenviar correo de activación al usuario id=%s: %s",
                getattr(user, "id", None),
                mail_err,
            )
            return Response(
                {"message": "No se pudo enviar el correo. Intente nuevamente."},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        user.refresh_from_db()
        return Response(
            {
                "message": "Correo enviado correctamente",
                "data": {
                    "email": getattr(user, "email_sin_prefijo", email_base),
                    **resolve_estado_acceso_usuario(user),
                },
            },
            status=status.HTTP_200_OK,
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[DjangoModelPermissions],
    )
    def exportar(self, request):
        """
        Exportar usuarios a Excel.
        """
        # Obtener el queryset filtrado del ViewSet (ya tiene los filtros aplicados)
        queryset = self.get_queryset()

        # Obtener columnas del modelo
        from ewoa.core.utils.exporter_excel_pdf import (
            ExcelGenerator,
            _filtrar_columnas_seleccionadas,
            _obtener_nombre_modelo_para_header,
        )

        todas_las_columnas = User.obtener_columnas_exportar()

        # Obtener columnas seleccionadas del query parameter
        columnas_param = request.query_params.get("columnas", None)
        columnas_seleccionadas = None
        if columnas_param:
            columnas_seleccionadas = [col.strip() for col in columnas_param.split(",")]
        # Filtrar columnas
        columnas_a_exportar = _filtrar_columnas_seleccionadas(
            todas_las_columnas, columnas_seleccionadas
        )
        # Generar Excel
        nombre_header = _obtener_nombre_modelo_para_header(User)
        excel = ExcelGenerator(file_name=f"reporte_usuarios.xlsx")
        return excel.generar(
            header=nombre_header,
            columnas=columnas_a_exportar,
            data_source=queryset.order_by("username"),
            mostrar_fecha_hora_generacion=True,
            request=request,
            nombre_hoja=nombre_header[:31],
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[DjangoModelPermissions],
    )
    def imprimir(self, request):
        """
        Imprimir usuarios en PDF.
        """
        # Obtener el queryset filtrado del ViewSet (ya tiene los filtros aplicados)
        queryset = self.get_queryset()

        # Obtener columnas del modelo
        from ewoa.core.utils.exporter_excel_pdf import (
            ReportLabGenerator,
            _filtrar_columnas_seleccionadas,
            _obtener_nombre_modelo_para_header,
        )

        todas_las_columnas = User.obtener_columnas_exportar()

        # Obtener columnas seleccionadas del query parameter
        columnas_param = request.query_params.get("columnas", None)
        columnas_seleccionadas = None
        if columnas_param:
            columnas_seleccionadas = [col.strip() for col in columnas_param.split(",")]
        # Filtrar columnas
        columnas_a_exportar = _filtrar_columnas_seleccionadas(
            todas_las_columnas, columnas_seleccionadas
        )
        # Generar PDF
        nombre_header = _obtener_nombre_modelo_para_header(User)
        pdf = ReportLabGenerator(file_name=f"reporte_usuarios.pdf")
        pdf_file = pdf.generar(
            columnas=columnas_a_exportar,
            data_source=queryset.order_by("username"),
            header=nombre_header,
            mostrar_fecha_hora_generacion=True,
            request=request,
        )
        return FileResponse(open(pdf_file, "rb"), content_type="application/pdf")

    @action(
        detail=True,
        methods=["get"],
        permission_classes=[DjangoModelPermissions],
    )
    def imprimir_permisos(self, request, pk=None):
        """
        Imprimir permisos asociados al usuario en PDF.
        """
        from ewoa.core.utils.exporter_excel_pdf import ReportLabGenerator

        usuario = self.get_object()
        if usuario.is_superuser:
            permisos_qs = Permission.objects.select_related("content_type").order_by(
                "content_type__app_label",
                "content_type__model",
                "codename",
            )
        else:
            permisos_directos = usuario.user_permissions.values_list("id", flat=True)
            permisos_grupo = Permission.objects.filter(group__user=usuario).values_list(
                "id", flat=True
            )
            permisos_ids = set(permisos_directos).union(set(permisos_grupo))
            permisos_qs = (
                Permission.objects.filter(id__in=permisos_ids)
                .select_related("content_type")
                .order_by(
                    "content_type__app_label",
                    "content_type__model",
                    "codename",
                )
            )

        registros = [
            {
                "app_label": permiso.content_type.app_label,
                "modelo": permiso.content_type.model,
                "codename": permiso.codename,
                "nombre": permiso.name,
            }
            for permiso in permisos_qs
        ]

        columnas = [
            ExportarColumnaProp(llave="app_label", titulo="Aplicación"),
            ExportarColumnaProp(llave="modelo", titulo="Modelo"),
            ExportarColumnaProp(llave="codename", titulo="Código"),
            ExportarColumnaProp(llave="nombre", titulo="Permiso"),
        ]

        username = getattr(usuario, "username_sin_prefijo", usuario.username)
        pdf = ReportLabGenerator(file_name=f"permisos_usuario_{usuario.id}.pdf")
        pdf_file = pdf.generar(
            columnas=columnas,
            data_source=registros,
            header=f"Permisos de usuario: {username}",
            mostrar_fecha_hora_generacion=True,
            request=request,
        )
        return FileResponse(open(pdf_file, "rb"), content_type="application/pdf")

    def _get_import_model(self):
        """
        Obtener instancia del modelo de importación.
        """
        if hasattr(self, "import_table"):
            return self.import_model(table=self.import_table)
        return self.import_model()

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[DjangoModelPermissions],
    )
    def obtener_campos_importar(self, request):
        """
        Obtener los campos disponibles para importar usuarios.
        """
        if self.import_model is None:
            return Response(
                {"error": "No se ha definido el modelo de importación"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        from ewoa.core.models.mixins import serializar_titulos_campos_importar

        import_model = self._get_import_model()
        modelo = import_model.destination_model()
        return Response(
            {
                "fields": serializar_titulos_campos_importar(
                    modelo.obtener_campos_importar()
                )
            }
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[DjangoModelPermissions],
    )
    def obtener_excel_base_importar(self, request):
        """
        Obtener Excel base con campos para importar usuarios.
        """
        if self.import_model is None:
            return Response(
                {"error": "No se ha definido el modelo de importación"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        from ewoa.core.models.mixins import obtener_excel_base_de_campos

        import_model = self._get_import_model()
        modelo = import_model.destination_model()
        campos = modelo.obtener_campos_importar()
        return obtener_excel_base_de_campos(
            campos,
            modelo._meta.verbose_name,
            modelo_cls=modelo,
            request=request,
        )

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[DjangoModelPermissions],
        parser_classes=[MultiPartParser, FormParser, JSONParser],
    )
    def importar(self, request):
        """
        Importar usuarios desde Excel.
        """
        if not hasattr(self, "import_model") or self.import_model is None:
            return Response(
                {
                    "message": "Problemas con el archivo",
                    "errors": [
                        {
                            "code": "IMP_000",
                            "message": "No se ha definido el modelo de importación",
                            "solution": "Contacte al administrador del sistema",
                            "field": "configuracion",
                        }
                    ],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        from ewoa.importer.utils import add_or_create_from_excel_handling_exceptions

        success, error_response, contadores = (
            add_or_create_from_excel_handling_exceptions(
                request=request,
                import_model=self.import_model,
                table=getattr(self, "import_table", None),
            )
        )

        # Si hubo errores de validación del archivo, retornar formato de error
        if not success and error_response:
            return Response(error_response, status=status.HTTP_400_BAD_REQUEST)

        # Si el proceso se completó (con o sin errores), retornar formato de éxito
        response_data = {
            "message": "Proceso de importación finalizada",
            "data": contadores,
        }

        return Response(response_data)

    def create(self, request, *args, **kwargs):
        try:
            # Verificar permisos primero (límite de plan lo hace RequireCanCreateUserPermission)
            from ewoa.users.on_prem_permissions import tiene_permiso_usuario

            if not tiene_permiso_usuario(request.user, "users.add_user"):
                raise UserAccessDeniedError()

            serializer = UserCreateSerializer(
                data=request.data, context={"request": request}
            )

            # Validar datos del serializer
            if not serializer.is_valid():
                # Manejar errores de validación
                errors = {}
                for field, field_errors in serializer.errors.items():
                    errors[field] = [
                        {
                            "code": "USR_0003",
                            "message": (
                                str(error)
                                if isinstance(error, str)
                                else "Se debe proporcionar un valor válido."
                            ),
                            "solution": f"Proporcione un valor válido para el campo {field}",
                        }
                        for error in field_errors
                    ]

                return MissingRequiredDataError().get_response(errors)

            # Detectar si es el primer usuario global para este correo base.
            # Normalizar siempre a correo sin prefijo empresa_N_ (el front puede enviar
            # "correo@dominio" o "128_correo@dominio"); si no, no se encuentra al usuario
            # de otra empresa y no se reutiliza el hash de contraseña.
            email = serializer.validated_data.get("email")
            email_base = self._email_base_from_user_email(email or "")
            existing_user_for_email = (
                self._get_existing_user_by_email_base(email_base)
                if email_base
                else None
            )
            is_first_global_for_email = existing_user_for_email is None

            # Evitar duplicado exacto en la misma empresa (correo prefijado final).
            empresa = serializer.validated_data.get("empresa") or getattr(
                request.user, "empresa", None
            )
            empresa_id = getattr(empresa, "id", None)
            prefixed_email = (
                f"{empresa_id}_{email_base}"
                if empresa_id and email_base
                else email_base
            )
            can_reuse_existing = False
            # Validar duplicado exacto en la misma empresa.
            # Si existe pero está soft-delete, se permite continuar porque el serializer
            # reactivará/reutilizará ese registro.
            if prefixed_email:
                existing_exact = User.all_objects.filter(
                    email__iexact=prefixed_email
                ).first()
                can_reuse_existing = bool(
                    existing_exact
                    and (
                        getattr(existing_exact, "is_deleted", False)
                        or not getattr(existing_exact, "is_active", True)
                    )
                )
                if existing_exact and not can_reuse_existing:
                    raise UserAlreadyExistsError()

            # Crear el usuario
            user = serializer.save()

            # Si el correo ya existía globalmente, reutilizar el mismo hash de contraseña
            # para mantener una contraseña única efectiva por correo base en el ecosistema.
            if existing_user_for_email and existing_user_for_email.id != user.id:
                user.password = existing_user_for_email.password
                user.save(update_fields=["password"])
                # Re-sincronizar para que la BD empresa también reciba el hash final.
                sync_user_to_company_db(user)

            # Correo de bienvenida (no bloqueante).
            try:
                empresa_nombre = (
                    getattr(getattr(user, "empresa", None), "razon_social", None)
                    or "Sin empresa"
                )
                # Reactivación (soft delete / inactivo): correo de usuario existente
                # (sin enlace de activación; conserva contraseña previa).
                include_reset_link = (
                    is_first_global_for_email and not can_reuse_existing
                )
                self._send_welcome_email(
                    email_base=email_base,
                    username_visible=getattr(
                        user, "username_sin_prefijo", user.username
                    ),
                    empresa_nombre=empresa_nombre,
                    include_reset_link=include_reset_link,
                    user=user,
                )
            except Exception as mail_err:
                logger.warning(
                    "No se pudo enviar correo de bienvenida al usuario id=%s: %s",
                    getattr(user, "id", None),
                    mail_err,
                )

            # Preparar respuesta exitosa
            return Response(
                {
                    "message": "Usuario creado exitosamente",
                    "data": UserSerializer(user).data,
                },
                status=status.HTTP_201_CREATED,
            )
        except ValidationError as e:
            # Normalizar errores de serializer/save al formato estándar del módulo.
            detail = getattr(e, "detail", {}) or {}
            if isinstance(detail, dict):
                if "username" in detail:
                    raise UserAlreadyExistsError.for_username()
                if "email" in detail:
                    raise UserAlreadyExistsError()
            raise
        except APIException:
            # Mantener el formato estructurado de excepciones de negocio
            # (message/errors/code) para que el frontend pueda interpretarlo.
            raise
        except IntegrityError as e:
            # Fallback defensivo ante carreras de concurrencia o validaciones omitidas:
            # responder en formato de negocio en lugar de error 500.
            exc_text = str(e)
            if "users_user_username_key" in exc_text:
                raise UserAlreadyExistsError.for_username()
            if "users_user_email_key" in exc_text or "duplicate key value" in exc_text:
                raise UserAlreadyExistsError()
            logger.warning("IntegrityError al crear usuario: %s", exc_text)
            return Response(
                {"message": "Error de integridad al crear usuario"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except Exception as e:
            # Error general al crear usuario
            return Response({"message": str(e)}, status=status.HTTP_400_BAD_REQUEST)

    def update(self, request, *args, **kwargs):
        try:
            from ewoa.users.on_prem_permissions import tiene_permiso_usuario

            if not tiene_permiso_usuario(request.user, "users.change_user"):
                raise UserAccessDeniedError()

            partial = kwargs.pop("partial", False)

            # Obtener la instancia del usuario
            instance = self.get_object()

            serializer = UserCreateSerializer(
                instance,
                data=request.data,
                partial=partial,
                context={"request": request},
            )

            # Validar datos del serializer
            if not serializer.is_valid():
                return UserUpdateError().get_response(
                    _errores_update_usuario(serializer)
                )

            email = serializer.validated_data.get("email")
            if _email_ya_usado(email, instance):
                raise UserAlreadyExistsError()

            # Actualizar el usuario
            user = serializer.save()

            return Response(
                {
                    "message": "Usuario modificado exitosamente",
                    "data": UserSerializer(user).data,
                },
                status=status.HTTP_200_OK,
            )

        except UserAlreadyExistsError:
            raise UserAlreadyExistsError()

        except UserAccessDeniedError:
            raise UserAccessDeniedError()

        except UserNotFoundError:
            raise UserNotFoundError()

        except APIException:
            # Mantener el formato estructurado de excepciones de negocio.
            raise
        except Exception as e:
            # Error general al modificar usuario
            return Response({"message": str(e)}, status=status.HTTP_400_BAD_REQUEST)

    def destroy(self, request, *args, **kwargs):
        try:
            # Verificar permisos primero
            from ewoa.users.on_prem_permissions import tiene_permiso_usuario

            if not tiene_permiso_usuario(request.user, "users.delete_user"):
                raise UserAccessDeniedError()

            # Obtener la instancia del usuario
            instance = self.get_object()

            from ewoa.users.services.global_empresa_access_service import (
                es_cuenta_servicio_global_en_empresa,
            )

            if es_cuenta_servicio_global_en_empresa(instance):
                return Response(
                    {
                        "message": (
                            "La cuenta de soporte global no se administra desde esta lista. "
                            "Contacte al administrador del sistema."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # Verificar que no se esté eliminando a sí mismo
            if instance.id == request.user.id:
                raise UserSelfDeleteError()

            _bloquear_borrado_unico_admin(instance)

            user_id = instance.id
            user_nombre = instance.get_full_name() or instance.username
            user_email = instance.email
            user_is_active = instance.is_active

            # Soft delete en BD de la empresa: marcar is_deleted=True y desactivar.
            # Solo si el alias ya está registrado (p. ej. por middleware). No llamar
            # get_company_db_name aquí: registra admin_db y contamina tests pytest-django.
            _soft_delete_usuario_empresa(instance, user_id)

            # Soft delete también en default (no borrar físicamente).
            # Esto permite reutilizar el mismo registro/correo cuando se vuelva a crear.
            instance.is_deleted = True
            instance.is_active = False
            instance.save(update_fields=["is_deleted", "is_active"])

            # Preparar respuesta exitosa
            response_data = {
                "id": user_id,
                "nombre": user_nombre,
                "email": user_email,
                "is_active": user_is_active,
            }

            return Response(
                {
                    "message": "Usuario eliminado exitosamente",
                    "data": response_data,
                },
                status=status.HTTP_200_OK,
            )

        except UserSelfDeleteError:
            return UserSelfDeleteError().get_response()

        except UserAdminDeleteError:
            return UserAdminDeleteError().get_response()

        except UserAccessDeniedError:
            return UserAccessDeniedError().get_response()

        except UserNotFoundError:
            return UserNotFoundError().get_response()

        except APIException:
            # Mantener el formato estructurado de excepciones de negocio.
            raise
        except Exception as e:
            # Error general al eliminar usuario
            return Response({"message": str(e)}, status=status.HTTP_400_BAD_REQUEST)


def _clear_other_sessions_for_user(user, keep_session_key: str | None = None):
    """Invalida las demás sesiones activas de este usuario (solo una sesión por
    usuario).

    No borra la fila: quita la autenticación y guarda un mensaje para el siguiente request
    (así el front puede mostrar el motivo sin depender de caché).
    Debe llamarse antes de login(request, user) para que la nueva sesión sea la única.
    """
    logger = logging.getLogger(__name__)
    store = SessionStore()
    keys_to_invalidate = []
    try:
        # Si no tenemos el session_key actual, no borramos para no eliminar
        # la misma sesión que Django intenta guardar en esta request.
        if not keep_session_key:
            return 0

        qs = Session.objects.filter(expire_date__gt=timezone.now()).only(
            "session_key", "session_data"
        )
        max_scan = int(getattr(settings, "LOGIN_MAX_SESSIONS_SCAN", 5000))
        for s in qs.iterator(chunk_size=200):
            if max_scan <= 0:
                break
            max_scan -= 1
            try:
                data = store.decode(s.session_data)
                if str(data.get("_auth_user_id")) == str(user.pk):
                    if s.session_key != keep_session_key:
                        keys_to_invalidate.append(s.session_key)
            except Exception:
                continue
        if keys_to_invalidate:
            detail_msg = getattr(
                settings,
                "SESSION_REVOKED_DETAIL_MESSAGE",
                DEFAULT_SESSION_REVOKED_DETAIL,
            )
            updated = 0
            for key in keys_to_invalidate:
                try:
                    row = Session.objects.get(session_key=key)
                except Session.DoesNotExist:
                    continue
                try:
                    data = store.decode(row.session_data)
                except Exception:
                    continue
                for k in list(data.keys()):
                    if k.startswith("_auth_user"):
                        data.pop(k, None)
                data[SESSION_REVOKED_SESSION_KEY] = detail_msg
                Session.objects.filter(session_key=key).update(
                    session_data=store.encode(data)
                )
                updated += 1
            logger.info(
                "Sesiones previas invalidadas para usuario id=%s (%d)",
                user.pk,
                updated,
            )
            return updated
    except Exception as e:
        logger.warning(
            "No se pudieron cerrar sesiones previas para usuario id=%s: %s",
            user.pk,
            e,
        )
    return 0


def _obtener_datos_empresa_faclatam(user):
    """Consulta el microservicio companies (co-apidian2025) con el NIT de la empresa del
    usuario.

    Devuelve el objeto dentro de data (primer elemento) o None.
    """
    if not getattr(user, "empresa_id", None) or not user.empresa:
        return None
    nit = (getattr(user.empresa, "nit", None) or "").strip()
    if not nit:
        return None
    base = (getattr(settings, "COMPANIES_API_URL", "") or "").rstrip("/")
    token = (getattr(settings, "COMPANIES_API_TOKEN", "") or "").strip()
    if not base or not token:
        return None
    try:
        url = f"{base}/companies?nit={urllib.parse.quote(nit)}"
        timeout_seconds = getattr(settings, "LOGIN_COMPANIES_API_TIMEOUT_SECONDS", 10)
        resp = http_requests.get(
            url,
            headers={"Authorization": f"Bearer {token}"},
            timeout=timeout_seconds,
        )
        if resp.status_code != 200:
            return None
        data = resp.json()
        items = data.get("data") or []
        if items and isinstance(items, list):
            return items[0]
        return None
    except Exception:
        logger = logging.getLogger(__name__)
        logger.warning("No se pudo obtener datos_empresa_faclatam para nit=%s", nit)
        return None


def _email_base_from_user_email(email_value: str) -> str:
    """
    Obtiene correo base removiendo prefijo empresa_ si existe.
    """
    current = (email_value or "").strip().lower()
    if "_" in current:
        return current.split("_", 1)[1]
    return current


def _obtener_empresas_disponibles_para_usuario(user):
    """Retorna empresas adicionales asociadas al usuario por correo base.

    Se excluye la empresa actual para soportar "cambiar de empresa" en frontend. Solo
    incluye empresas donde exista una cuenta activa y no eliminada para ese correo.
    """
    if getattr(settings, "ERP_SINGLE_TENANT", False):
        return []
    email_base = _email_base_from_user_email(getattr(user, "email", "") or "")
    if not email_base:
        return []

    related_users = User.all_objects.filter(
        Q(email__iexact=email_base) | Q(email__iendswith="_" + email_base),
        is_active=True,
        is_deleted=False,
    )

    current_empresa_id = getattr(user, "empresa_id", None)
    empresa_ids = {
        empresa_id
        for empresa_id in related_users.values_list("empresa_id", flat=True)
        if empresa_id and empresa_id != current_empresa_id
    }
    if not empresa_ids:
        return []

    empresas = (
        SuscriptorEmpresa.objects.using("default")
        .filter(id__in=empresa_ids)
        .values("id", "nit", "razon_social")
        .order_by("razon_social")
    )

    return [
        {
            "id": str(e["id"]),
            "nit": (e.get("nit") or "").strip(),
            "razon_social": (e.get("razon_social") or "").strip(),
        }
        for e in empresas
    ]


def _build_authenticated_user_payload(request, user):
    """Arma el JSON de usuario tras login() (misma forma que POST /auth/login/).

    Usado en activación de cuenta nueva y en login normal.
    """
    user_serializer = UserSerializer(user, context={"request": request})
    data = user_serializer.data
    if getattr(user, "empresa_id", None) and data.get("empresa"):
        from ewoa.core.services.plan_session import sync_user_plan_session

        sync_user_plan_session(request, data["empresa"])
        request.session["certificado_digital"] = data["empresa"].get(
            "certificado_digital"
        )
        try:
            from ewoa.core.services.company_db_resolver import resolve_company_db_alias
            from ewoa.inventory.services.folio_resumen_service import (
                obtener_avisos_folios,
                obtener_totales_folios,
            )
            from ewoa.users.services.user_role_service import (
                ensure_company_role_groups,
                ensure_default_role_groups,
            )
            from ewoa.users.utils import reset_company_db_connection

            ensure_default_role_groups()
            db_name = resolve_company_db_alias(user.empresa_id) or "default"
            ensure_company_role_groups(db_name)
            if hasattr(user, "_perm_cache"):
                user._perm_cache = {}
            from ewoa.core.utils.tenant_schema import is_tenant_inventory_setup_pending

            data["tenant_setup_pending"] = is_tenant_inventory_setup_pending(user)
            totales = obtener_totales_folios(db_name)
            data["tiene_folios"] = totales.folios_disponibles > 0
            data["folios_disponibles"] = totales.folios_disponibles
            data["avisos_folios"] = obtener_avisos_folios(db_name)
        except Exception:
            reset_company_db_connection(
                resolve_company_db_alias(user.empresa_id)
                if getattr(user, "empresa_id", None)
                else None
            )
            data["avisos_folios"] = []
            if "tiene_folios" not in data:
                data["tiene_folios"] = True
            if "folios_disponibles" not in data:
                data["folios_disponibles"] = 0
            if "tenant_setup_pending" not in data:
                data["tenant_setup_pending"] = False
    if "tenant_setup_pending" not in data:
        data["tenant_setup_pending"] = False
    response_data = dict(data)
    if "tiene_folios" in data:
        response_data["tiene_folios"] = data["tiene_folios"]
    if "folios_disponibles" in data:
        response_data["folios_disponibles"] = data["folios_disponibles"]
    if "avisos_folios" in data:
        response_data["avisos_folios"] = data["avisos_folios"]
    if "tiene_folios" not in response_data:
        response_data["tiene_folios"] = True
    if "folios_disponibles" not in response_data:
        response_data["folios_disponibles"] = 0
    if "tenant_setup_pending" in data:
        response_data["tenant_setup_pending"] = data["tenant_setup_pending"]
    elif "tenant_setup_pending" not in response_data:
        response_data["tenant_setup_pending"] = False
    from ewoa.pos.services.proceso_diario_operacion_service import (
        ProcesoDiarioOperacionService,
    )

    tenant_db = None
    if getattr(user, "empresa_id", None):
        from ewoa.core.services.company_db_resolver import resolve_company_db_alias

        tenant_db = resolve_company_db_alias(user.empresa_id) or "default"
    response_data["proceso_diario"] = ProcesoDiarioOperacionService.payload_para_front(
        using_db=tenant_db
    )
    response_data["datos_empresa_faclatam"] = _obtener_datos_empresa_faclatam(user)
    response_data["empresas_disponibles"] = _obtener_empresas_disponibles_para_usuario(
        user
    )
    try:
        from rest_framework.authtoken.models import Token

        token, _ = Token.objects.get_or_create(user=user)
        response_data["auth_token"] = token.key
    except Exception:
        pass
    try:
        from ewoa.common.services.parametrizacion_dashboard_service import (
            ParametrizacionDashboardService,
        )

        ParametrizacionDashboardService.agregar_a_payload_usuario(response_data)
    except Exception:
        from ewoa.common.constants.dashboard_widgets import mapa_visibilidad_por_defecto

        response_data["dashboard_widgets"] = mapa_visibilidad_por_defecto()
    return response_data


class LoginView(APIView):

    permission_classes = (AllowAny,)

    def post(self, request, format=None):
        serializer = LoginSerializer(data=request.data)
        if serializer.is_valid():
            user = serializer.validated_data["user"]
            # Aseguramos que exista el session_key antes de cerrar sesiones previas.
            if not request.session.session_key:
                request.session.save()
            if getattr(settings, "LOGIN_CLEAR_OTHER_SESSIONS", True):
                _clear_other_sessions_for_user(
                    user, keep_session_key=request.session.session_key
                )
            login(request, user)

            set_current_user(user)
            if getattr(user, "empresa_id", None):
                from ewoa.core.services.company_db_resolver import (
                    resolve_company_db_alias,
                )

                resolve_company_db_alias(int(user.empresa_id))
            if getattr(settings, "LOGIN_SYNC_USER_TO_COMPANY_DB", True):
                from ewoa.users.utils import sync_user_to_company_db

                sync_user_to_company_db(user)

            def write_login_audit_log():
                try:
                    create_log_manual(
                        request=request,
                        action_description=f"Login exitoso para usuario {getattr(user, 'username_sin_prefijo', user.username)}",
                        additional_data={
                            "tipo_acceso": "login_exitoso",
                            "metodo": "credenciales",
                            "user_id": user.id,
                            "username": getattr(
                                user, "username_sin_prefijo", user.username
                            ),
                        },
                    )
                except Exception as e:
                    logging.getLogger(__name__).warning(
                        "No se pudo registrar log de acceso tras login: %s",
                        e,
                        exc_info=True,
                    )

            transaction.on_commit(write_login_audit_log)

            try:
                response_data = _build_authenticated_user_payload(request, user)
            except Exception:
                logging.getLogger(__name__).exception(
                    "Payload de login incompleto para usuario id=%s",
                    user.pk,
                )
                response_data = {
                    "id": user.pk,
                    "username": getattr(user, "username_sin_prefijo", user.username),
                    "email": getattr(user, "email_sin_prefijo", user.email),
                    "empresa_id": getattr(user, "empresa_id", None),
                    "tenant_setup_pending": False,
                    "tiene_folios": True,
                    "folios_disponibles": 0,
                    "avisos_folios": [],
                }
            logging.getLogger(__name__).info(
                "Login exitoso usuario id=%s empresa_id=%s",
                user.pk,
                getattr(user, "empresa_id", None),
            )
            return Response(response_data, status=200)

        # Registrar log de acceso fallido con información detallada para auditoría
        username = request.data.get("username", request.data.get("email", ""))
        ip_address = request.META.get("REMOTE_ADDR", "")
        user_agent = request.META.get("HTTP_USER_AGENT", "")

        logger = logging.getLogger(__name__)

        # Obtener el error del serializer
        error_data = serializer.errors

        # Detectar si es error de usuario inactivo
        is_inactive_user = False
        error_code = None

        # Verificar si el error es de usuario inactivo (AUTH_003)
        if isinstance(error_data, dict):
            # Buscar en non_field_errors
            if "non_field_errors" in error_data:
                non_field_errors = error_data.get("non_field_errors", [])
                if non_field_errors and isinstance(non_field_errors[0], dict):
                    error_dict = non_field_errors[0]
                    if "errors" in error_dict:
                        errors_list = error_dict.get("errors", [])
                        if errors_list and isinstance(errors_list[0], dict):
                            error_code = errors_list[0].get("code")
                            if error_code == "AUTH_003":
                                is_inactive_user = True
            # También verificar si el error está directamente en el formato correcto
            elif "errors" in error_data:
                errors_list = error_data.get("errors", [])
                if errors_list and isinstance(errors_list[0], dict):
                    error_code = errors_list[0].get("code")
                    if error_code == "AUTH_003":
                        is_inactive_user = True
        # Registrar log detallado para auditoría interna
        if is_inactive_user:
            logger.warning(
                f"Intento de login fallido - Usuario inactivo - Username/Email: {username}, "
                f"IP: {ip_address}, User-Agent: {user_agent}"
            )
        else:
            logger.warning(
                f"Intento de login fallido - Username/Email: {username}, "
                f"IP: {ip_address}, User-Agent: {user_agent}"
            )

        # Intentar registrar en la bitácora de acceso (username sin prefijo para mostrar)
        try:
            from ewoa.users.models import User as UserModel

            username_display = UserModel._valor_sin_prefijo_empresa(username)
            additional_data = {
                "tipo_acceso": "login_fallido",
                "metodo": "credenciales",
                "username": username_display,
                "ip_address": ip_address,
                "user_agent": user_agent,
            }
            if is_inactive_user:
                additional_data["razon"] = "usuario_inactivo"

            create_log_manual(
                request=request,
                action_description=f"Intento de login fallido para usuario {username_display}"
                + (" - Usuario inactivo" if is_inactive_user else ""),
                additional_data=additional_data,
            )
        except Exception as e:
            logger.error(f"Error al registrar log de acceso fallido: {e}")
        # Formato estándar de respuesta de error
        response_data = {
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
        # Si el error viene de validate() y está en non_field_errors
        if isinstance(error_data, dict) and "non_field_errors" in error_data:
            non_field_errors = error_data.get("non_field_errors", [])
            if non_field_errors:
                # Si el primer error es un diccionario con nuestro formato estándar
                if isinstance(non_field_errors[0], dict):
                    error_dict = non_field_errors[0]
                    # Verificar si ya tiene el formato correcto con "message" y "errors"
                    if "message" in error_dict and "errors" in error_dict:
                        response_data = error_dict
                    else:
                        # Formato antiguo, convertir al nuevo formato
                        response_data = {
                            "message": error_dict.get(
                                "message", "Credenciales inválidas"
                            ),
                            "errors": [
                                {
                                    "code": error_dict.get("code", "AUTH_001"),
                                    "message": error_dict.get(
                                        "message", "Usuario o contraseña incorrectos"
                                    ),
                                    "solution": error_dict.get("solution", ""),
                                    "field": error_dict.get("field"),
                                }
                            ],
                        }
                # Si es un string, usar mensaje genérico
                elif isinstance(non_field_errors[0], str):
                    response_data = {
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
        # Si hay errores de campo específicos (username, password, etc.)
        # Esto solo debería ocurrir si faltan campos requeridos
        elif isinstance(error_data, dict):
            # Verificar si ya tiene el formato correcto con "message" y "errors"
            if "message" in error_data and "errors" in error_data:
                response_data = error_data
            else:
                # Convertir errores de campo al formato estándar
                errors_list = []
                for field, errors in error_data.items():
                    if isinstance(errors, list):
                        for error in errors:
                            if isinstance(error, dict):
                                errors_list.append(error)
                            else:
                                errors_list.append(
                                    {
                                        "code": "AUTH_002",
                                        "message": str(error),
                                        "solution": "",
                                        "field": field,
                                    }
                                )
                    else:
                        errors_list.append(
                            {
                                "code": "AUTH_002",
                                "message": str(errors),
                                "solution": "",
                                "field": field,
                            }
                        )
                response_data = {
                    "message": "Falta(n) dato(s) requerido(s)",
                    "errors": errors_list,
                }

        # Usar código de estado 401 para todos los errores de autenticación
        # (incluyendo usuario inactivo, ya que es un problema de autenticación)
        return Response(response_data, status=status.HTTP_401_UNAUTHORIZED)


class LogoutView(APIView):
    permission_classes = (IsAuthenticated,)

    def post(self, request, format=None):
        # Registrar log de logout antes de cerrar sesión
        try:
            create_log_manual(
                request=request,
                action_description=f"Logout para usuario {getattr(request.user, 'username_sin_prefijo', request.user.username)}",
                additional_data={
                    "tipo_acceso": "logout",
                    "user_id": request.user.id,
                    "username": getattr(
                        request.user, "username_sin_prefijo", request.user.username
                    ),
                },
            )
        except Exception as e:
            logger = logging.getLogger(__name__)
            logger.error(f"Error al registrar log de logout: {e}")

        from ewoa.core.services.plan_validator import (
            SESSION_KEY_PLAN_EMPRESA_ID,
            SESSION_KEY_PLAN_SUSCRIPCION,
        )

        for key in (SESSION_KEY_PLAN_EMPRESA_ID, SESSION_KEY_PLAN_SUSCRIPCION):
            request.session.pop(key, None)
        logout(request)
        return Response(status=204)


def _error_cambio_empresa(message, code, error_message, solution, field, http_status):
    return Response(
        {
            "message": message,
            "errors": [
                {
                    "code": code,
                    "message": error_message,
                    "solution": solution,
                    "field": field,
                }
            ],
        },
        status=http_status,
    )


def _usuario_cambio_empresa(request):
    nit_empresa = (request.data.get("nit_empresa") or "").strip()
    if not nit_empresa:
        return _error_cambio_empresa(
            "Debe enviar el NIT de la empresa",
            "AUTH_002",
            "El campo nit_empresa es obligatorio",
            "",
            "nit_empresa",
            status.HTTP_400_BAD_REQUEST,
        )

    empresa_destino = (
        SuscriptorEmpresa.objects.using("default")
        .filter(nit__iexact=nit_empresa)
        .first()
    )
    if not empresa_destino:
        return _error_cambio_empresa(
            "La empresa con ese NIT no existe",
            "AUTH_004",
            "La empresa con ese NIT no existe",
            "Verifique el NIT o contacte al administrador.",
            "nit_empresa",
            status.HTTP_400_BAD_REQUEST,
        )

    email_base = _email_base_from_user_email(getattr(request.user, "email", "") or "")
    if not email_base:
        return _error_cambio_empresa(
            "Usuario no autorizado para la empresa seleccionada",
            "AUTH_001",
            "Usuario no autorizado para la empresa seleccionada",
            "",
            None,
            status.HTTP_403_FORBIDDEN,
        )

    # all_objects: el manager por defecto filtra la empresa de la sesión.
    usuario_destino = User.all_objects.filter(
        Q(email__iexact=email_base) | Q(email__iendswith="_" + email_base),
        empresa_id=empresa_destino.id,
        is_deleted=False,
    ).first()
    if not usuario_destino:
        return _error_cambio_empresa(
            "Usuario no autorizado para la empresa seleccionada",
            "AUTH_001",
            "Usuario no autorizado para la empresa seleccionada",
            "No existe una cuenta activa con su correo en esa empresa.",
            None,
            status.HTTP_403_FORBIDDEN,
        )
    if not usuario_destino.is_active:
        return _error_cambio_empresa(
            "Usuario inactivo",
            "AUTH_003",
            "Su cuenta en la empresa seleccionada está desactivada.",
            "Contacte al administrador para activar su acceso.",
            None,
            status.HTTP_403_FORBIDDEN,
        )
    return usuario_destino


def _recover_default_db_if_aborted() -> None:
    """
    Evita 'transaction is aborted' en default (ATOMIC_REQUESTS + error ignorado).
    """
    conn = connections["default"]
    try:
        if getattr(conn, "needs_rollback", False):
            conn.rollback()
    except Exception:
        pass
    close_old_connections()


def _login_usuario_empresa(request, usuario_destino):
    if not request.session.session_key:
        request.session.save()
    if getattr(settings, "LOGIN_CLEAR_OTHER_SESSIONS", True):
        _clear_other_sessions_for_user(
            usuario_destino, keep_session_key=request.session.session_key
        )
    login(
        request,
        usuario_destino,
        backend="ewoa.users.backends.EmailOrUsernameBackend",
    )
    set_current_user(usuario_destino)
    if getattr(settings, "LOGIN_SYNC_USER_TO_COMPANY_DB", True):
        sync_user_to_company_db(usuario_destino)
    # Tras sync tenant + señal user_logged_in: limpiar transacción abortada o conexión
    # stale antes del serializer.
    _recover_default_db_if_aborted()


def _rellenar_folios_cambio(request, data, usuario_destino):
    if not getattr(usuario_destino, "empresa_id", None):
        return
    if not data.get("empresa"):
        return
    from ewoa.core.services.plan_session import sync_user_plan_session

    sync_user_plan_session(request, data["empresa"])
    request.session["certificado_digital"] = data["empresa"].get("certificado_digital")
    try:
        from ewoa.core.services.company_db_resolver import get_company_db_name
        from ewoa.inventory.services.folio_resumen_service import (
            obtener_avisos_folios,
            obtener_totales_folios,
        )

        db_name = get_company_db_name(usuario_destino.empresa_id) or "default"
        totales = obtener_totales_folios(db_name)
        data["tiene_folios"] = totales.folios_disponibles > 0
        data["folios_disponibles"] = totales.folios_disponibles
        data["avisos_folios"] = obtener_avisos_folios(db_name)
    except Exception:
        data["avisos_folios"] = []
        if "tiene_folios" not in data:
            data["tiene_folios"] = True
        if "folios_disponibles" not in data:
            data["folios_disponibles"] = 0


def _copiar_folios_respuesta(response_data, data):
    if "tiene_folios" in data:
        response_data["tiene_folios"] = data["tiene_folios"]
    if "folios_disponibles" in data:
        response_data["folios_disponibles"] = data["folios_disponibles"]
    if "avisos_folios" in data:
        response_data["avisos_folios"] = data["avisos_folios"]
    if "tiene_folios" not in response_data:
        response_data["tiene_folios"] = True
    if "folios_disponibles" not in response_data:
        response_data["folios_disponibles"] = 0


def _agregar_token_cambio(response_data, usuario_destino):
    try:
        from rest_framework.authtoken.models import Token

        token, _ = Token.objects.get_or_create(user=usuario_destino)
        response_data["auth_token"] = token.key
    except Exception:
        return


def _agregar_dashboard_cambio(response_data):
    try:
        from ewoa.common.services.parametrizacion_dashboard_service import (
            ParametrizacionDashboardService,
        )

        ParametrizacionDashboardService.agregar_a_payload_usuario(response_data)
    except Exception:
        from ewoa.common.constants.dashboard_widgets import mapa_visibilidad_por_defecto

        response_data["dashboard_widgets"] = mapa_visibilidad_por_defecto()


def _payload_cambio_empresa(request, usuario_destino):
    _recover_default_db_if_aborted()
    user_serializer = UserSerializer(usuario_destino, context={"request": request})
    data = user_serializer.data
    _rellenar_folios_cambio(request, data, usuario_destino)
    response_data = dict(user_serializer.data)
    _copiar_folios_respuesta(response_data, data)
    response_data["datos_empresa_faclatam"] = _obtener_datos_empresa_faclatam(
        usuario_destino
    )
    response_data["empresas_disponibles"] = _obtener_empresas_disponibles_para_usuario(
        usuario_destino
    )
    _agregar_token_cambio(response_data, usuario_destino)
    _agregar_dashboard_cambio(response_data)
    return response_data


class SwitchCompanyView(APIView):
    """
    Cambia empresa de sesión sin pedir contraseña nuevamente.
    """

    permission_classes = (IsAuthenticated,)

    def post(self, request, format=None):
        if getattr(settings, "ERP_SINGLE_TENANT", False):
            return _error_cambio_empresa(
                "Cambio de empresa no disponible",
                "AUTH_011",
                "Esta instalación usa una sola empresa.",
                "Contacte al administrador local si necesita otro acceso.",
                "nit_empresa",
                status.HTTP_403_FORBIDDEN,
            )
        _recover_default_db_if_aborted()
        usuario_destino = _usuario_cambio_empresa(request)
        if isinstance(usuario_destino, Response):
            return usuario_destino
        _login_usuario_empresa(request, usuario_destino)
        return Response(_payload_cambio_empresa(request, usuario_destino), status=200)


class GoogleLoginView(APIView):
    permission_classes = (AllowAny,)

    def _generate_username(self, email):
        base_username = email.split("@")[0]
        username = base_username
        counter = 1

        while User.objects.filter(username=username).exists():
            username = f"{base_username}{counter}"
            counter += 1

        return username

    def post(self, request, format=None):
        try:
            token = request.data.get("token")

            if not token:
                return Response(
                    {
                        "message": "Falta el token de Google",
                        "errors": [
                            {
                                "code": "AUTH_002",
                                "message": "No se envió el token de autenticación de Google.",
                                "solution": "Use el botón «Iniciar sesión con Google» en la pantalla de acceso.",
                                "field": "token",
                            }
                        ],
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            try:
                idinfo = id_token.verify_oauth2_token(
                    token, requests.Request(), settings.GOOGLE_CLIENT_ID
                )
            except Exception as e:
                raise ValueError(str(e))

            if idinfo["iss"] not in [
                "accounts.google.com",
                "https://accounts.google.com",
            ]:
                raise ValueError("Token no válido")

            email = (idinfo.get("email") or "").strip()
            if not email:
                raise ValueError("El token no contiene email")
            given_name = idinfo.get("given_name", "")
            family_name = idinfo.get("family_name", "")

            # Buscar usuario por email: coincide exacto o con prefijo empresa (ej. 12_jose@gmail.com)
            # En la BD admin puede haber 12_jose@gmail.com, 9_jose@gmail.com, etc.
            candidates = User.all_objects.filter(
                Q(email__iexact=email) | Q(email__iendswith="_" + email),
                is_deleted=False,
            )
            active_candidates = candidates.filter(is_active=True)

            if not candidates.exists():
                try:
                    create_log_manual(
                        request=request,
                        action_description=f"Login fallido con Google - Usuario no registrado: {email}",
                        additional_data={
                            "tipo_acceso": "login_fallido",
                            "metodo": "google_oauth",
                            "email": email,
                            "razon": "usuario_no_registrado",
                        },
                    )
                except Exception as log_error:
                    logger = logging.getLogger(__name__)
                    logger.error(
                        f"Error al registrar log de acceso fallido - usuario no registrado: {log_error}"
                    )
                raise UserNotRegisteredError(email=email)

            nit_empresa = (request.data.get("nit_empresa") or "").strip()
            if nit_empresa:
                empresa = SuscriptorEmpresa.objects.filter(
                    nit__iexact=nit_empresa
                ).first()
                if not empresa:
                    return Response(
                        {
                            "message": "La empresa indicada no existe",
                            "errors": [
                                {
                                    "code": "AUTH_004",
                                    "message": "No existe una empresa registrada con los datos indicados.",
                                    "solution": "Verifique la empresa seleccionada o inicie sesión con usuario y contraseña.",
                                    "field": "nit_empresa",
                                }
                            ],
                        },
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                user = candidates.filter(empresa_id=empresa.id).first()
                if not user:
                    return Response(
                        {
                            "message": "No tiene cuenta en esa empresa",
                            "errors": [
                                {
                                    "code": "AUTH_005",
                                    "message": "Su correo no tiene una cuenta asociada a la empresa seleccionada.",
                                    "solution": "Elija otra empresa o contacte al administrador.",
                                    "field": "nit_empresa",
                                }
                            ],
                        },
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                if not user.is_active:
                    return Response(
                        {
                            "message": "Usuario inactivo",
                            "errors": [
                                {
                                    "code": "AUTH_003",
                                    "message": "Su cuenta en esta empresa está desactivada.",
                                    "solution": "Contacte al administrador para activar su acceso o elija otra empresa.",
                                    "field": None,
                                }
                            ],
                        },
                        status=status.HTTP_400_BAD_REQUEST,
                    )
            elif not active_candidates.exists():
                try:
                    create_log_manual(
                        request=request,
                        action_description=f"Login fallido con Google - Usuario inactivo (todas las cuentas): {email}",
                        additional_data={
                            "tipo_acceso": "login_fallido",
                            "metodo": "google_oauth",
                            "email": email,
                            "razon": "usuario_inactivo",
                        },
                    )
                except Exception as log_error:
                    logger = logging.getLogger(__name__)
                    logger.error(
                        f"Error al registrar log de acceso fallido - usuario inactivo: {log_error}"
                    )
                raise UserInactivoError()
            elif active_candidates.count() == 1:
                user = active_candidates.first()
            else:
                empresa_ids = list(
                    active_candidates.exclude(empresa_id__isnull=True)
                    .values_list("empresa_id", flat=True)
                    .distinct()
                )
                if len(empresa_ids) == 1:
                    user = active_candidates.filter(empresa_id=empresa_ids[0]).first()
                elif not empresa_ids:
                    return Response(
                        {
                            "message": "Configuración de usuario incompleta",
                            "errors": [
                                {
                                    "code": "AUTH_006",
                                    "message": "No se pudo determinar la empresa para su cuenta. Contacte al administrador.",
                                    "solution": "El administrador debe asignar la empresa a su usuario.",
                                    "field": "empresa",
                                }
                            ],
                        },
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                else:
                    empresas_disponibles = []
                    for eid in empresa_ids:
                        empresa_obj = SuscriptorEmpresa.objects.filter(id=eid).first()
                        if empresa_obj:
                            empresas_disponibles.append(
                                {
                                    "id": empresa_obj.id,
                                    "nit": empresa_obj.nit,
                                    "razon_social": empresa_obj.razon_social or "",
                                }
                            )
                    empresas_disponibles.sort(
                        key=lambda x: (x.get("razon_social") or "").lower()
                    )

                    payload = {
                        "message": "Varias empresas disponibles",
                        "errors": [
                            {
                                "code": "AUTH_006",
                                "message": (
                                    "Su correo tiene varias cuentas activas en distintas empresas. "
                                    "Seleccione con cuál desea ingresar."
                                ),
                                "solution": (
                                    "Elija la empresa en el cuadro de diálogo o indique la empresa "
                                    "en el formulario e intente de nuevo con Google."
                                ),
                                "field": "nit_empresa",
                            }
                        ],
                    }
                    if empresas_disponibles:
                        payload["requiere_seleccion_empresa"] = True
                        payload["empresas_disponibles"] = empresas_disponibles

                    return Response(
                        payload,
                        status=status.HTTP_400_BAD_REQUEST,
                    )

            # Usuario existe, actualizar información si es necesario
            if not user.first_name and given_name:
                user.first_name = given_name
            if not user.last_name and family_name:
                user.last_name = family_name
                user.save(update_fields=["first_name", "last_name"])

            # Verificar si el usuario está activo
            if not user.is_active:
                try:
                    create_log_manual(
                        request=request,
                        action_description=f"Login fallido con Google - Usuario inactivo: {email}",
                        additional_data={
                            "tipo_acceso": "login_fallido",
                            "metodo": "google_oauth",
                            "email": email,
                            "user_id": user.id,
                            "username": user.username,
                            "razon": "usuario_inactivo",
                        },
                    )
                except Exception as log_error:
                    logger = logging.getLogger(__name__)
                    logger.error(
                        f"Error al registrar log de acceso fallido - usuario inactivo: {log_error}"
                    )

                raise UserInactivoError()

            if not request.session.session_key:
                request.session.save()
            if getattr(settings, "LOGIN_CLEAR_OTHER_SESSIONS", True):
                _clear_other_sessions_for_user(
                    user, keep_session_key=request.session.session_key
                )
            login(request, user, backend="django.contrib.auth.backends.ModelBackend")

            def write_google_login_audit_log():
                try:
                    create_log_manual(
                        request=request,
                        action_description=f"Login exitoso con Google para usuario {getattr(user, 'username_sin_prefijo', user.username)}",
                        additional_data={
                            "tipo_acceso": "login_exitoso",
                            "metodo": "google_oauth",
                            "user_id": user.id,
                            "username": getattr(
                                user, "username_sin_prefijo", user.username
                            ),
                            "email": (
                                getattr(user, "email_sin_prefijo", user.email)
                                if user
                                else email
                            ),
                            "es_usuario_nuevo": False,
                        },
                    )
                except Exception as e:
                    logging.getLogger(__name__).warning(
                        "No se pudo registrar log de acceso tras login Google: %s",
                        e,
                        exc_info=True,
                    )

            transaction.on_commit(write_google_login_audit_log)

            user_serializer = UserSerializer(user, context={"request": request})

            response_data = dict(user_serializer.data)
            response_data["is_new_user"] = False  # Siempre será False ahora
            response_data["message"] = "Login exitoso"
            response_data["datos_empresa_faclatam"] = _obtener_datos_empresa_faclatam(
                user
            )
            response_data["empresas_disponibles"] = (
                _obtener_empresas_disponibles_para_usuario(user)
            )

            if getattr(user, "empresa_id", None) and response_data.get("empresa"):
                from ewoa.core.services.plan_session import sync_user_plan_session

                sync_user_plan_session(request, response_data["empresa"])
                request.session["certificado_digital"] = response_data["empresa"].get(
                    "certificado_digital"
                )
                try:
                    from ewoa.core.services.company_db_resolver import (
                        get_company_db_name,
                    )
                    from ewoa.inventory.services.folio_resumen_service import (
                        obtener_avisos_folios,
                        obtener_porcentaje_notificacion_folios,
                        obtener_totales_folios,
                    )

                    db_name = get_company_db_name(user.empresa_id) or "default"
                    totales = obtener_totales_folios(db_name)
                    response_data["tiene_folios"] = totales.folios_disponibles > 0
                    response_data["folios_disponibles"] = totales.folios_disponibles
                    porcentaje_cfg = obtener_porcentaje_notificacion_folios(db_name)
                    print(
                        f"[LOGIN Google] Folios: disponibles={totales.folios_disponibles}, "
                        f"adquiridos_totales={totales.folios_adquiridos_totales}, "
                        f"porcentaje_notificacion={porcentaje_cfg}%"
                    )
                    response_data["avisos_folios"] = obtener_avisos_folios(db_name)
                except Exception:
                    response_data["avisos_folios"] = []
                    if "tiene_folios" not in response_data:
                        response_data["tiene_folios"] = True
                    if "folios_disponibles" not in response_data:
                        response_data["folios_disponibles"] = 0

            # Asegurar que el front siempre reciba tiene_folios y folios_disponibles
            if "tiene_folios" not in response_data:
                response_data["tiene_folios"] = True
            if "folios_disponibles" not in response_data:
                response_data["folios_disponibles"] = 0

            try:
                from rest_framework.authtoken.models import Token

                token, _ = Token.objects.get_or_create(user=user)
                response_data["auth_token"] = token.key
            except Exception:
                pass
            return Response(response_data, status=200)

        except (
            UserNotRegisteredError,
            UserInactivoError,
            GoogleTokenError,
            GoogleAuthenticationError,
        ) as e:
            # Estas excepciones ya tienen el formato correcto
            return Response(e.detail, status=e.status_code)
        except ValueError as e:
            # Registrar log de acceso fallido con Google
            try:
                create_log_manual(
                    request=request,
                    action_description=f"Login fallido con Google: {str(e)}",
                    additional_data={
                        "tipo_acceso": "login_fallido",
                        "metodo": "google_oauth",
                        "error": str(e),
                    },
                )
            except Exception as log_error:
                logger = logging.getLogger(__name__)
                logger.error(
                    f"Error al registrar log de acceso fallido con Google: {log_error}"
                )

            raise GoogleTokenError(error_message=str(e))
        except Exception as e:
            raise GoogleAuthenticationError()


class GetCSRFToken(APIView):
    """Vista para obtener la cookie CSRF necesaria para las peticiones POST.

    Esta vista establece la cookie CSRF en la respuesta.
    """

    permission_classes = []

    @method_decorator(ensure_csrf_cookie)
    def get(self, request, *args, **kwargs):
        return JsonResponse({"detail": "CSRF cookie set"})


def _propagar_password_cambio(user):
    try:
        AllUsersViewSet._propagate_password_hash_to_same_email_users(user)
    except Exception:
        logger.warning(
            "No se pudo sincronizar el cambio de contraseña del usuario %s "
            "(o sus duplicados por correo base) en la BD de empresa",
            getattr(user, "username", user.pk),
            exc_info=True,
        )


def _token_cambio_password(token):
    restablecer_pass = (
        RestablecerPass.objects.using("default").filter(token=token).first()
    )
    if not restablecer_pass:
        return Response({"message": "Token inválido"}, status=400)
    if restablecer_pass.estado != RestablecerPassChoices.PENDIENTE:
        return Response({"message": "Token inválido"}, status=400)
    if restablecer_pass.expiracion < timezone.now():
        return Response({"message": "El token ha expirado"}, status=400)
    user = (
        User._base_manager.using("default").filter(pk=restablecer_pass.user_id).first()
    )
    if not user:
        return Response({"message": "Token inválido"}, status=400)
    return restablecer_pass, user


def _login_tras_activar_password(request, user):
    if not request.session.session_key:
        request.session.save()
    if getattr(settings, "LOGIN_CLEAR_OTHER_SESSIONS", True):
        _clear_other_sessions_for_user(
            user, keep_session_key=request.session.session_key
        )
    login(
        request,
        user,
        backend="ewoa.users.backends.EmailOrUsernameBackend",
    )
    set_current_user(user)
    if getattr(settings, "LOGIN_SYNC_USER_TO_COMPANY_DB", True):
        sync_user_to_company_db(user)
    payload = _build_authenticated_user_payload(request, user)
    payload["message"] = "Contraseña configurada correctamente"
    payload["auto_login"] = True
    return Response(payload, status=200)


class ResetPasswordViewSet(viewsets.ViewSet):
    """
    Endpoints públicos: sin sesión ni token (validate/reset/change password).
    """

    authentication_classes = ()
    permission_classes = (AllowAny,)

    @action(detail=False, methods=["POST"], url_path="reset_password")
    def reset_password(self, request, format=None):
        serializer = ResetPasswordSerializer(data=request.data)
        if serializer.is_valid():
            email = (serializer.validated_data.get("email") or "").strip()
            email_lookup = email.lower()
            qs = User.all_objects.using("default").filter(is_deleted=False)
            user = qs.filter(email__iexact=email).first()
            if not user:
                user = (
                    qs.filter(email__iendswith="_" + email_lookup)
                    .order_by("id")
                    .first()
                )
            if not user:
                return Response(
                    {"message": "El email no existe."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            url_frontend = "https://oceanicunno.com"

            token = str(uuid.uuid4())
            expiracion = timezone.now() + timedelta(
                hours=HORAS_VIGENCIA_ENLACE_RESTABLECIMIENTO
            )
            RestablecerPass.objects.using("default").create(
                user=user,
                token=token,
                expiracion=expiracion,
                es_activacion_inicial=False,
            )

            # Enviar correo electrónico con el token
            try:
                self._send_reset_email(email, token, user.username, url_frontend)
            except ValidationError as e:
                return Response({"message": e.messages}, status=400)
            except APIException:
                raise
            except Exception as e:
                logging.getLogger(__name__).exception(
                    "Error inesperado al enviar correo de restablecimiento a %s",
                    email,
                )
                from ewoa.users.exceptions import EnvioCorreoUsuarioError

                raise EnvioCorreoUsuarioError() from e

            return Response(
                {"message": "Token enviado correctamente al correo"}, status=200
            )
        return Response(serializer.errors, status=400)

    def _send_reset_email(self, email, token, username, url_frontend):
        """
        Envía correo de restablecimiento de contraseña vía AWS SES.
        """
        from ewoa.common.services.reset_password_email import (
            enviar_correo_reset_password,
        )

        reset_url = f"{url_frontend}/reset-password/{token}"
        enviar_correo_reset_password(email=email, reset_url=reset_url)

    @action(detail=False, methods=["GET"], url_path="validate_token/(?P<token>[^/.]+)")
    def validate_token(self, request, token, format=None):
        """
        Valida el token solo contra users_restablecerpass en BD default.
        """
        token = (token or "").strip()
        restablecer_pass = (
            RestablecerPass.objects.using("default")
            .filter(
                token=token,
                estado=RestablecerPassChoices.PENDIENTE,
            )
            .first()
        )
        if not restablecer_pass:
            return Response({"message": "Token invalido"}, status=400)
        if restablecer_pass.expiracion < timezone.now():
            return Response({"message": "Tiempo de expiración del token"}, status=400)

        user = (
            User._base_manager.using("default")
            .filter(pk=restablecer_pass.user_id)
            .first()
        )
        email = _email_base_from_user_email(user.email if user else "")

        return Response(
            {
                "message": "Token valido",
                "es_activacion_inicial": bool(
                    getattr(restablecer_pass, "es_activacion_inicial", False)
                ),
                "email": email,
            },
            status=200,
        )

    @action(detail=False, methods=["POST"], url_path="change_password")
    def change_password(self, request, format=None):
        token = (request.data.get("token") or "").strip()
        new_password = request.data.get("new_password")
        confirm_password = request.data.get("confirm_password")

        if not all([token, new_password, confirm_password]):
            return Response({"message": "Todos los campos son requeridos"}, status=400)

        if new_password != confirm_password:
            return Response({"message": "Las contraseñas no coinciden"}, status=400)

        try:
            validado = _token_cambio_password(token)
            if isinstance(validado, Response):
                return validado
            restablecer_pass, user = validado
            user.set_password(new_password)
            user.save(using="default")
            _propagar_password_cambio(user)

            restablecer_pass.estado = RestablecerPassChoices.PROCESADO
            restablecer_pass.fecha_restablecido = timezone.now()
            restablecer_pass.save(
                using="default",
                update_fields=["estado", "fecha_restablecido"],
            )
            if getattr(restablecer_pass, "es_activacion_inicial", False):
                return _login_tras_activar_password(request, user)
            return Response(
                {
                    "message": "Contraseña cambiada correctamente",
                    "auto_login": False,
                },
                status=200,
            )
        except Exception as exc:
            return Response({"message": str(exc)}, status=400)


class LogAccesoViewSet(viewsets.ReadOnlyModelViewSet):
    """
    ViewSet para consultar logs de acceso de usuarios Solo permite lectura (GET) por
    seguridad.
    """

    serializer_class = LogAccesoSerializer
    queryset = LogAcceso.objects.all()
    permission_classes = [IsAuthenticated]
    filter_backends = (OrderingFilter,)  # Removemos DjangoFilterBackend
    pagination_class = CustomPageNumberPagination

    # Removemos filterset_fields ya que no tenemos filtros
    ordering_fields = ["inicio_sesion", "cierre_sesion", "usuario__username"]
    ordering = ["-inicio_sesion"]

    # Deshabilitar la interfaz web de filtros
    def get_schema_operation_parameters(self, path, method):
        return []

    def get_queryset(self):
        queryset = super().get_queryset()
        if not _table_exists_on_queryset(queryset, LogAcceso._meta.db_table):
            logger.warning(
                "Tabla %s ausente en alias=%s; se retorna queryset vacío en log_acceso.",
                LogAcceso._meta.db_table,
                queryset.db,
            )
            return queryset.none()

        if not hasattr(self, "_logged_this_request"):
            LogEstadisticaFuncionalidad.sumar_contador(self.request)
            self._logged_this_request = True

        # Verificar si el usuario es administrador (superuser)
        is_admin = self.request.user.is_superuser

        # Si no es administrador, forzar filtro para que solo vea sus propios logs
        # Ignorar cualquier filtro de usuario que intente enviar
        if not is_admin:
            queryset = queryset.filter(usuario=self.request.user)
        else:
            # Si es administrador, puede ver todos los logs y aplicar filtros
            # Filtrar por ID de usuario (si se proporciona)
            usuario_id = self.request.query_params.get("usuario")
            if usuario_id:
                try:
                    usuario_id = int(usuario_id)
                    queryset = queryset.filter(usuario__id=usuario_id)
                except (ValueError, TypeError):
                    pass  # Ignorar ID inválido

            # Filtrar por nombre de usuario (username) - búsqueda parcial
            usuario_nombre = self.request.query_params.get("usuario_nombre", "").strip()
            if usuario_nombre:
                queryset = queryset.filter(usuario__username__icontains=usuario_nombre)

            # También usar el parámetro 'search' para buscar por username, email o nombre completo
            search = self.request.query_params.get("search", "").strip()
            if search:
                queryset = queryset.filter(
                    Q(usuario__username__icontains=search)
                    | Q(usuario__email__icontains=search)
                    | Q(usuario__first_name__icontains=search)
                    | Q(usuario__last_name__icontains=search)
                    | Q(usuario__name__icontains=search)
                )

        # Filtrar por tipo de acceso (aplicable tanto para admin como para usuarios normales)
        tipo_acceso = self.request.query_params.get("tipo_acceso", "").strip()
        if tipo_acceso:
            queryset = queryset.filter(tipo_acceso=tipo_acceso)

        # Filtrar por fecha inicial (aplicable tanto para admin como para usuarios normales)
        fecha_inicial = self.request.query_params.get("fecha_inicial", "").strip()
        if fecha_inicial:
            try:
                from datetime import datetime

                fecha_inicial_dt = datetime.strptime(fecha_inicial, "%Y-%m-%d").replace(
                    hour=0, minute=0, second=0, microsecond=0
                )
                queryset = queryset.filter(inicio_sesion__gte=fecha_inicial_dt)
            except ValueError:
                pass  # Ignorar formato de fecha inválido

        # Filtrar por fecha final (aplicable tanto para admin como para usuarios normales)
        fecha_final = self.request.query_params.get("fecha_final", "").strip()
        if fecha_final:
            try:
                from datetime import datetime

                fecha_final_dt = datetime.strptime(fecha_final, "%Y-%m-%d").replace(
                    hour=23, minute=59, second=59, microsecond=999999
                )
                queryset = queryset.filter(inicio_sesion__lte=fecha_final_dt)
            except ValueError:
                pass  # Ignorar formato de fecha inválido

            # También usar el parámetro 'search' para buscar por username, email o nombre completo
            search = self.request.query_params.get("search", "").strip()
            if search:
                queryset = queryset.filter(
                    Q(usuario__username__icontains=search)
                    | Q(usuario__email__icontains=search)
                    | Q(usuario__first_name__icontains=search)
                    | Q(usuario__last_name__icontains=search)
                    | Q(usuario__name__icontains=search)
                )

        # Filtrar por tipo de acceso (aplicable tanto para admin como para usuarios normales)
        tipo_acceso = self.request.query_params.get("tipo_acceso", "").strip()
        if tipo_acceso:
            queryset = queryset.filter(tipo_acceso=tipo_acceso)

        # Filtrar por fecha inicial (aplicable tanto para admin como para usuarios normales)
        fecha_inicial = self.request.query_params.get("fecha_inicial", "").strip()
        if fecha_inicial:
            try:
                from datetime import datetime

                fecha_inicial_dt = datetime.strptime(fecha_inicial, "%Y-%m-%d").replace(
                    hour=0, minute=0, second=0, microsecond=0
                )
                queryset = queryset.filter(inicio_sesion__gte=fecha_inicial_dt)
            except ValueError:
                pass  # Ignorar formato de fecha inválido

        # Filtrar por fecha final (aplicable tanto para admin como para usuarios normales)
        fecha_final = self.request.query_params.get("fecha_final", "").strip()
        if fecha_final:
            try:
                from datetime import datetime

                fecha_final_dt = datetime.strptime(fecha_final, "%Y-%m-%d").replace(
                    hour=23, minute=59, second=59, microsecond=999999
                )
                queryset = queryset.filter(inicio_sesion__lte=fecha_final_dt)
            except ValueError:
                pass  # Ignorar formato de fecha inválido

        return queryset

    @action(detail=False, methods=["GET"], url_path="estadisticas")
    def estadisticas_acceso(self, request):
        """Endpoint para obtener estadísticas de acceso.

        - Si el usuario es admin: puede ver estadísticas de todos los usuarios
        - Si no es admin: solo puede ver sus propias estadísticas
        """
        # get_queryset() ya aplica la restricción correcta según si es admin o no
        queryset = self.get_queryset()

        # Estadísticas básicas
        total_logins = queryset.filter(tipo_acceso="login", exitoso=True).count()
        total_logouts = queryset.filter(tipo_acceso="logout").count()

        # Último acceso
        ultimo_acceso = queryset.filter(tipo_acceso="login", exitoso=True).first()

        # Métodos de acceso más usados
        metodos_acceso = (
            queryset.filter(tipo_acceso="login", exitoso=True)
            .values("metodo")
            .annotate(count=models.Count("id"))
            .order_by("-count")
        )

        data = {
            "total_logins": total_logins,
            "total_logouts": total_logouts,
            "ultimo_acceso": (
                self.get_serializer(ultimo_acceso).data if ultimo_acceso else None
            ),
            "metodos_acceso": list(metodos_acceso),
        }

        return Response(
            {"message": "Estadísticas de acceso obtenidas exitosamente", "data": data}
        )


class InfoEmpresaUsuarioView(APIView):
    """
    Vista para obtener información de empresa y usuario.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, format=None):
        try:
            user = request.user

            # Obtener información de la empresa
            empresa = user.empresa

            if user.is_superuser:
                tipo_usuario = "A"
            else:
                tipo_usuario = "U"

            # Preparar datos de empresa
            info_empresa = {}
            if empresa:
                info_empresa = {
                    "nit": empresa.nit,
                    "nombre": empresa.razon_social,
                    "tipo_persona": getattr(empresa, "tipo_persona", None) or "natural",
                    # "logo": "",
                }

            # Preparar datos de usuario
            favoritos = UsuarioFavoritoViewSet.get_estadisticas_funcionalidad(
                user, UsuarioFavoritoViewSet.MAX_FAVORITOS
            )
            info_usuario = {
                "nombre": user.get_full_name() or user.username,
                "email": user.email,
                "tipo": tipo_usuario,
                "ultimo_acceso": user.last_login,
                "permisos": [],
                "favoritos": favoritos["favoritos"],
                "mas_usados": favoritos["mas_usados"],
            }

            data = {"info_empresa": info_empresa, "info_usuario": info_usuario}

            return Response(
                {"message": "Datos empresa y usuario", "data": data},
                status=status.HTTP_200_OK,
            )

        except Exception as e:
            return Response(
                {"message": f"Error al obtener información: {str(e)}"},
                status=status.HTTP_400_BAD_REQUEST,
            )


class UsuarioFavoritoViewSet(viewsets.ModelViewSet):
    serializer_class = UsuarioFavoritoSerializer
    queryset = UsuarioFavorito.objects.all()
    permission_classes = [IsAuthenticated]
    MAX_FAVORITOS = 20

    def get_queryset(self):
        return self.queryset.order_by("id")

    def create(self, request, *args, **kwargs):
        try:
            data = request.data
            data["usuario"] = request.user.id

            serializer = self.get_serializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            self.perform_create(serializer)
            return Response(
                {
                    "message": "Favorito creado correctamente",
                    "data": serializer.data,
                },
                status=200,
            )
        except ValidationError as e:
            return Response({"error": handle_errors(e)}, status=400)
        except Exception as e:
            return Response({"error": handle_errors(e)}, status=400)

    def destroy(self, request, *args, **kwargs):
        try:
            instancia = self.get_object()
            instancia.delete()
            serializer = self.get_serializer(instancia)
            return Response(
                {
                    "message": "Favorito removido exitosamente",
                    "data": serializer.data,
                },
                status=200,
            )
        except Exception as e:
            return Response({"error": handle_errors(e)}, status=400)

    def update(self, request, *args, **kwargs):
        try:
            data = request.data
            data["usuario"] = request.user.id
            serializer = self.get_serializer(self.get_object(), data=request.data)
            serializer.is_valid(raise_exception=True)
            self.perform_update(serializer)
            return Response(
                {
                    "message": "Favorito actualizado exitosamente",
                    "data": serializer.data,
                },
                status=200,
            )
        except ValidationError as e:
            return Response({"error": handle_errors(e)}, status=400)
        except Exception as e:
            return Response({"error": handle_errors(e)}, status=400)

    @action(
        detail=False,
        methods=["GET"],
        url_path="registrar-uso",
    )
    def registrar_uso(self, request, *args, **kwargs):
        """Incrementa el contador de uso para sugerencias (mas_usados).

        El front envía la misma clave de menú que en favoritos: ?option-key=<key>
        """
        if not request.query_params.get("option-key"):
            return Response(
                {"error": "option-key es requerido"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        LogEstadisticaFuncionalidad.sumar_contador(request)
        return Response({"ok": True}, status=status.HTTP_200_OK)

    @action(
        detail=False,
        methods=["GET"],
        url_path="favoritos",
    )
    def get_favoritos_usuario(self, request, *args, **kwargs):
        user = request.user

        data = self.get_estadisticas_funcionalidad(user, self.MAX_FAVORITOS)

        return Response(
            {
                "message": "Favoritos obtenidos exitosamente",
                "data": data,
            },
            status=200,
        )

    @staticmethod
    def get_estadisticas_funcionalidad(user, max_favoritos):
        # En algunos esquemas antiguos/restaurados puede faltar el DDL de estas tablas.
        # No tumbar la vista de perfil; devolver listas vacias y registrar warning.
        favoritos = UsuarioFavorito.objects.filter(usuario=user)[:max_favoritos]
        if not _table_exists_on_queryset(favoritos, UsuarioFavorito._meta.db_table):
            logger.warning(
                "Tabla %s ausente para usuario=%s; se retorna favoritos vacio. "
                "Ejecute migrate_empresa para sincronizar el esquema.",
                UsuarioFavorito._meta.db_table,
                getattr(user, "id", None),
            )
            favoritos = UsuarioFavorito.objects.none()
            favoritos_count = 0
            opciones_favoritas = set()
        else:
            favoritos = UsuarioFavorito.objects.filter(usuario=user)[:max_favoritos]
            favoritos_count = favoritos.count()
            opciones_favoritas = set(favoritos.values_list("opcion", flat=True))

        estadisticas = (
            LogEstadisticaFuncionalidad.objects.filter(usuario=user)
            .exclude(opcion__in=opciones_favoritas)
            .order_by("-contador")[:max_favoritos]
        )
        if not _table_exists_on_queryset(
            estadisticas, LogEstadisticaFuncionalidad._meta.db_table
        ):
            logger.warning(
                "Tabla %s ausente para usuario=%s; se retorna mas_usados vacio. "
                "Ejecute migrate_empresa para sincronizar el esquema.",
                LogEstadisticaFuncionalidad._meta.db_table,
                getattr(user, "id", None),
            )
            estadisticas = LogEstadisticaFuncionalidad.objects.none()

        if favoritos_count == 0:
            if estadisticas.count() > max_favoritos:
                estadisticas = estadisticas[:max_favoritos]

            favoritos_data = []
            estadisticas_data = LogEstadisticaFuncionalidadSerializer(
                estadisticas, many=True
            ).data
        else:
            if favoritos_count >= max_favoritos:
                favoritos_data = UsuarioFavoritoSerializer(favoritos, many=True).data
                estadisticas_data = []
            else:
                favoritos_data = UsuarioFavoritoSerializer(favoritos, many=True).data
                estadisticas_limite = max_favoritos - favoritos_count
                if estadisticas.count() > estadisticas_limite:
                    estadisticas = estadisticas[:estadisticas_limite]
                estadisticas_data = LogEstadisticaFuncionalidadSerializer(
                    estadisticas, many=True
                ).data

        data = {
            "favoritos": favoritos_data,
            "mas_usados": estadisticas_data,
        }
        return data


class LogEstadisticaFuncionalidadViewSet(viewsets.ModelViewSet):
    serializer_class = LogEstadisticaFuncionalidadSerializer
    queryset = LogEstadisticaFuncionalidad.objects.all()
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return self.queryset.order_by("id")


class MensajeriaSsoView(APIView):
    """
    Inicia SSO con https://mensajeria.oceanicsa.com/api/sso usando datos del
    usuario y empresa autenticados. Devuelve redirect_url (/auth/sso?code=...) al front.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        from ewoa.users.services.mensajeria_sso_service import iniciar_sso_mensajeria

        return _respuesta_sso_oceanic(
            request,
            iniciar_sso_mensajeria,
            servicio="mensajería",
        )


class OsdSsoView(APIView):
    """
    Inicia SSO con https://osdpruebas.oceanicsa.com/api/sso/login/ (Mesa de Ayuda).
    Devuelve redirect_url (/cuenta/sso/entrar/?code=...) al front.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        from ewoa.users.services.mensajeria_sso_service import iniciar_sso_osd

        cuenta_url = (request.data.get("cuenta_url") or "").strip() or None

        return _respuesta_sso_oceanic(
            request,
            iniciar_sso_osd,
            servicio="Mesa de Ayuda",
            cuenta_url=cuenta_url,
        )


def _respuesta_sso_oceanic(
    request, iniciar_fn, *, servicio: str, cuenta_url: str | None = None
):
    import requests as http_requests

    from ewoa.users.services.mensajeria_sso_service import MensajeriaSsoError

    user = request.user
    empresa = getattr(user, "empresa", None)
    if not empresa:
        return Response(
            {"detail": "El usuario no tiene una empresa asociada."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    email = (
        getattr(user, "email_sin_prefijo", None) or getattr(user, "email", None) or ""
    )
    nombre = (getattr(user, "name", None) or "").strip() or email.split("@")[0]
    empresa_nombre = (getattr(empresa, "razon_social", None) or "").strip()
    nit = (getattr(empresa, "nit", None) or "").strip()

    try:
        kwargs = {
            "email": email,
            "nombre": nombre,
            "empresa_nombre": empresa_nombre,
            "nit": nit,
        }
        if cuenta_url is not None:
            kwargs["cuenta_url"] = cuenta_url
        url = iniciar_fn(**kwargs)
        return Response({"url": url}, status=status.HTTP_200_OK)
    except MensajeriaSsoError as exc:
        return Response(
            {"detail": str(exc)},
            status=status.HTTP_400_BAD_REQUEST,
        )
    except http_requests.HTTPError:
        return Response(
            {"detail": f"El servicio de {servicio} rechazó la solicitud SSO."},
            status=status.HTTP_502_BAD_GATEWAY,
        )
    except Exception:
        logger.exception("Error inesperado en SSO %s", servicio)
        return Response(
            {"detail": f"No se pudo iniciar el acceso a {servicio}."},
            status=status.HTTP_502_BAD_GATEWAY,
        )
