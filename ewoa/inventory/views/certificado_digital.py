"""Vistas de habilitación DIAN bajo inventario (certificado digital).

Siguen el formato del proyecto: ViewSet + action, servicio, excepciones con
Response(e.detail, status=e.status_code).
"""

import logging
import re

from django.conf import settings
from django.db import connections
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.viewsets import ViewSet

from ewoa.core.errors.errores_certificado import (
    CertificadoCreateError,
    CertificadoEmpresaRequiredError,
    CertificadoNoPerteneceEmpresaError,
    CertificadoSoftwareRequiredError,
)
from ewoa.core.middleware import set_current_user
from ewoa.core.serializers.habilitacion_dian import (
    SubirCertificadoManualSerializer,
    SubirCertificadoRPASerializer,
)
from ewoa.core.services.certificado_digital_service import CertificadoDigitalService
from ewoa.core.services.company_db_resolver import CompanyDbResolver

logger = logging.getLogger(__name__)


def _refrescar_sesion_certificado_digital_tras_alta(request) -> None:
    """
    Tras subir certificado: alinear sesión con catálogo admin (permisos DIAN).
    """
    user = getattr(request, "user", None)
    empresa_id = getattr(user, "empresa_id", None) if user else None
    if not empresa_id:
        return
    from ewoa.core.services.plan_admin_service import get_plan_suscripcion_from_admin
    from ewoa.core.services.plan_session import sync_user_plan_session

    empresa_payload = get_plan_suscripcion_from_admin(empresa_id)
    if empresa_payload:
        sync_user_plan_session(request, empresa_payload)
        request.session.modified = True


class HabilitacionDianCertificadoViewSet(ViewSet):
    """ViewSet para acciones de certificado digital (habilitación DIAN).

    Solo expone la acción 'subir' (POST).
    """

    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    @action(detail=False, methods=["get"], url_path="activo")
    def activo(self, request):
        """
        Metadatos del certificado activo (sin archivo ni contraseña).
        """
        set_current_user(request.user)
        empresa_id = getattr(request.user, "empresa_id", None)
        if empresa_id:
            eid = int(empresa_id)
            CertificadoDigitalService.sincronizar_catalogo_desde_tenant_si_ausente(eid)
            CertificadoDigitalService.refrescar_sesion_certificado_catalogo(
                request, eid
            )
        try:
            data = CertificadoDigitalService.obtener_certificado_activo(request.user)
        except CertificadoEmpresaRequiredError as e:
            return Response(e.detail, status=e.status_code)
        if not data:
            return Response(
                {"message": "No hay certificado activo.", "data": None},
                status=status.HTTP_200_OK,
            )
        return Response(
            {"message": "Certificado activo.", "data": data},
            status=status.HTTP_200_OK,
        )

    @action(detail=False, methods=["post"], url_path="subir")
    def subir(self, request):
        """
        Subir certificado digital .pfx/.p12 (manual).
        """
        # Con Token auth el middleware corre antes de que DRF asigne request.user;
        # fijar empresa/BD aquí para que el router use la BD de la empresa.
        set_current_user(request.user)

        serializer = SubirCertificadoManualSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        logger.info(
            "[habilitacion-dian] Usuario %s solicita subir certificado",
            request.user,
        )

        try:
            result = CertificadoDigitalService.subir_certificado_manual(
                request.user, data
            )
            _refrescar_sesion_certificado_digital_tras_alta(request)
            return Response(result, status=status.HTTP_201_CREATED)
        except (
            CertificadoEmpresaRequiredError,
            CertificadoNoPerteneceEmpresaError,
            CertificadoSoftwareRequiredError,
            CertificadoCreateError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(detail=False, methods=["post"], url_path="sincronizar-sesion")
    def sincronizar_sesion(self, request):
        """
        Alinea session certificado_digital con tenant + catálogo admin.
        """
        set_current_user(request.user)
        empresa_id = getattr(request.user, "empresa_id", None)
        if not empresa_id:
            raise CertificadoEmpresaRequiredError()
        eid = int(empresa_id)
        CertificadoDigitalService.sincronizar_catalogo_desde_tenant_si_ausente(eid)
        CertificadoDigitalService.refrescar_sesion_certificado_catalogo(request, eid)
        cert = request.session.get("certificado_digital") or {}
        vigente = CertificadoDigitalService.tenant_tiene_certificado_vigente(eid)
        activo = cert.get("activo") is True or vigente
        return Response(
            {
                "message": "Sesión de certificado actualizada.",
                "activo": activo,
                "certificado_digital": cert,
            },
            status=status.HTTP_200_OK,
        )

    @action(detail=False, methods=["post"], url_path="sincronizar-faclatam")
    def sincronizar_faclatam(self, request):
        """
        Encola el certificado activo en Faclatam (silencioso en wizard pruebas).
        """
        set_current_user(request.user)
        empresa = getattr(request.user, "empresa", None)
        if not empresa:
            raise CertificadoEmpresaRequiredError()
        try:
            omitir_environment = bool(
                (request.data or {}).get("omitir_environment")
                or (request.data or {}).get("contexto_pruebas_habilitacion")
            )
            encolado = (
                CertificadoDigitalService.sincronizar_certificado_activo_con_faclatam(
                    request.user,
                    empresa,
                    incluir_environment_produccion=not omitir_environment,
                )
            )
            return Response(
                {
                    "message": (
                        "Certificado encolado en Faclatam."
                        if encolado
                        else "Sin certificado activo o sin datos para Faclatam."
                    ),
                    "data": {"encolado": encolado},
                },
                status=status.HTTP_200_OK,
            )
        except CertificadoCreateError as e:
            return Response(e.detail, status=e.status_code)

    @action(detail=False, methods=["post"], url_path="registrar-renovacion")
    def registrar_renovacion(self, request):
        """Registra la renovación (segundo año) del certificado si corresponde.

        El certificado se compra por 2 años; la renovación es cada año.
        """
        set_current_user(request.user)

        empresa = getattr(request.user, "empresa", None)
        if not empresa:
            raise CertificadoEmpresaRequiredError()

        resultado = CertificadoDigitalService.registrar_renovacion_si_corresponde(
            empresa.id
        )
        return Response(resultado, status=status.HTTP_200_OK)


def _normalizar_nit_busqueda(valor: str) -> str:
    """
    Quita puntos, guiones y dígito de verificación para comparar.
    """
    limpio = re.sub(r"[.\s]", "", valor.strip())
    limpio = re.sub(r"-\d$", "", limpio)
    return limpio.replace("-", "")


@method_decorator(csrf_exempt, name="dispatch")
class SubirCertificadoRPAView(APIView):
    """Endpoint para que el microservicio RPA suba certificados .p12 recibidos por
    correo electrónico (monitoreo IMAP Camerfirma).

    Autenticación vía header X-RPA-Token (settings.RPA_API_TOKEN).
    No requiere usuario Django; resuelve la empresa por NIT.

    POST /api/inventario/habilitacion-dian/certificado/subir-rpa/
    Headers:
        X-RPA-Token: <token>
    Body (multipart/form-data):
        archivo, password, nit_empresa, + metadatos opcionales del certificado
    """

    permission_classes = []  # Sin autenticación de usuario
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        # ── 1. Validar token RPA ──────────────────────────────────────
        token = request.headers.get("X-RPA-Token", "")
        expected_token = getattr(settings, "RPA_API_TOKEN", "")

        if not expected_token:
            logger.error("[RPA-CERT] RPA_API_TOKEN no configurado en settings")
            return Response(
                {"message": "Configuración de seguridad no disponible"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        if not token or token != expected_token:
            logger.warning(
                "[RPA-CERT] Token inválido — IP: %s",
                request.META.get("REMOTE_ADDR", "N/A"),
            )
            return Response(
                {"message": "Token de autenticación inválido"},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        # ── 2. Validar payload ────────────────────────────────────────
        serializer = SubirCertificadoRPASerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        nit_empresa = _normalizar_nit_busqueda(data.pop("nit_empresa"))

        logger.info(
            "[RPA-CERT] Recibido certificado para empresa NIT=%s — archivo=%s",
            nit_empresa,
            data["archivo"].name,
        )

        # ── 3. Buscar empresa por NIT en Admin DB ────────────────────
        from ewoa.core.services.admin_db_service import AdminDbService

        AdminDbService._ensure_admin_connection()

        try:
            with connections[AdminDbService.ADMIN_DB_NAME].cursor() as cursor:
                cursor.execute(
                    """
                    SELECT id, razon_social
                    FROM core_suscriptorempresa
                    WHERE REPLACE(REPLACE(nit, '.', ''), '-', '') = %s
                       OR nit = %s
                    LIMIT 1
                    """,
                    [nit_empresa, nit_empresa],
                )
                row = cursor.fetchone()
        except Exception as exc:
            logger.exception("[RPA-CERT] Error consultando Admin DB: %s", exc)
            return Response(
                {
                    "message": "Error interno al consultar la base de datos. Intente de nuevo más tarde."
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        if not row:
            logger.warning(
                "[RPA-CERT] Empresa con NIT=%s no encontrada en Admin DB",
                nit_empresa,
            )
            return Response(
                {
                    "message": f"No se encontró ninguna empresa registrada con el NIT {nit_empresa}."
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        company_id, razon_social = row
        logger.info(
            "[RPA-CERT] Empresa encontrada: id=%s, razón_social=%s",
            company_id,
            razon_social,
        )

        # ── 4. Resolver y configurar BD de la empresa ─────────────────
        try:
            db_name = CompanyDbResolver.resolve_company_db(company_id)
        except (ValueError, Exception) as exc:
            logger.exception(
                "[RPA-CERT] Error resolviendo BD de empresa %s: %s",
                company_id,
                exc,
            )
            return Response(
                {
                    "message": "Error al conectar con la base de datos de la empresa. Contacte al soporte."
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        # ── 5. Guardar certificado en la BD de la empresa ─────────────
        try:
            result = CertificadoDigitalService.subir_certificado_rpa(data, db_name)
            return Response(result, status=status.HTTP_201_CREATED)
        except CertificadoCreateError as e:
            return Response(e.detail, status=e.status_code)
        except Exception as exc:
            logger.exception("[RPA-CERT] Error inesperado: %s", exc)
            return Response(
                {
                    "message": "Error inesperado al guardar el certificado. Contacte al soporte."
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
