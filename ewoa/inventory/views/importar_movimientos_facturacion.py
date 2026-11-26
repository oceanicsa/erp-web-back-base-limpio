"""
API: importación masiva de movimientos de facturación desde Excel.
"""

from rest_framework import status
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.viewsets import GenericViewSet

from ewoa.core.models.mixins import (
    obtener_excel_base_de_campos,
    serializar_titulos_campos_importar,
)
from ewoa.core.permissions.plan_permissions import (
    PlanActivoPermission,
    RequireModuloFacturacionPermission,
)
from ewoa.inventory.models.importar_movimientos_job import (
    ImportarMovimientosFacturacionJob,
)
from ewoa.inventory.services.importar_movimientos_facturacion_campos import (
    obtener_campos_plantilla_movimientos,
    obtener_filas_ejemplo_plantilla_movimientos,
)
from ewoa.inventory.services.importar_movimientos_facturacion_job_service import (
    ImportarMovimientosFacturacionJobService,
)
from ewoa.inventory.services.importar_movimientos_facturacion_service import (
    ImportarMovimientosFacturacionError,
    ImportarMovimientosFacturacionService,
    listar_tipos_documento_importables,
)
from ewoa.utils.permissions import get_dynamic_permissions


class ImportarMovimientosFacturacionViewSet(GenericViewSet):
    """
    Plantilla, validación e importación de movimientos (cabecera + ítems).
    """

    parser_classes = [MultiPartParser, FormParser]

    def get_permissions(self):
        return [
            PlanActivoPermission(),
            RequireModuloFacturacionPermission(),
            *super().get_permissions(),
        ]

    @action(
        detail=False,
        methods=["get"],
        url_path="tipos-documento",
        permission_classes=[
            get_dynamic_permissions(["inventory.view_documento"], methods=["GET"])
        ],
    )
    def tipos_documento(self, request):
        data = listar_tipos_documento_importables(request.user)
        return Response({"data": data})

    @action(
        detail=False,
        methods=["get"],
        url_path="campos-importar",
        permission_classes=[
            get_dynamic_permissions(["inventory.view_documento"], methods=["GET"])
        ],
    )
    def campos_importar(self, request):
        tipo_id = request.query_params.get("tipo_documento_id")
        if not tipo_id:
            return Response(
                {
                    "message": "Falta tipo_documento_id",
                    "errors": [{"field": "tipo_documento_id"}],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            tipo = ImportarMovimientosFacturacionService.obtener_tipo_documento(
                request.user, int(tipo_id)
            )
        except (ValueError, ImportarMovimientosFacturacionError) as exc:
            if isinstance(exc, ImportarMovimientosFacturacionError):
                return Response(exc.detail, status=exc.status_code)
            return Response(
                {"message": str(exc), "errors": [{"message": str(exc)}]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        campos = obtener_campos_plantilla_movimientos(tipo)
        return Response(
            {
                "fields": serializar_titulos_campos_importar(campos),
                "tipo_documento_id": tipo.id,
            }
        )

    @action(
        detail=False,
        methods=["get"],
        url_path="plantilla-excel",
        permission_classes=[
            get_dynamic_permissions(["inventory.view_documento"], methods=["GET"])
        ],
    )
    def plantilla_excel(self, request):
        tipo_id = request.query_params.get("tipo_documento_id")
        if not tipo_id:
            return Response(
                {"message": "Falta tipo_documento_id"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            tipo = ImportarMovimientosFacturacionService.obtener_tipo_documento(
                request.user, int(tipo_id)
            )
        except (ValueError, ImportarMovimientosFacturacionError) as exc:
            if isinstance(exc, ImportarMovimientosFacturacionError):
                return Response(exc.detail, status=exc.status_code)
            return Response(
                {"message": str(exc), "errors": [{"message": str(exc)}]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        campos = obtener_campos_plantilla_movimientos(tipo)
        filas = obtener_filas_ejemplo_plantilla_movimientos(tipo, campos)
        nombre = f"importar_movimientos_{tipo.codigo}"
        return obtener_excel_base_de_campos(
            campos, nombre, filas_ejemplo=filas, request=request
        )

    def _archivo_desde_request(self, request):
        return request.FILES.get("archivo") or request.FILES.get("file")

    @action(
        detail=False,
        methods=["post"],
        url_path="validar",
        permission_classes=[
            get_dynamic_permissions(["inventory.add_documento"], methods=["POST"])
        ],
    )
    def validar(self, request):
        try:
            tipo_id = request.data.get("tipo_documento_id") or request.query_params.get(
                "tipo_documento_id"
            )
            archivo = self._archivo_desde_request(request)
            if not tipo_id:
                raise ImportarMovimientosFacturacionError(
                    message="Falta el tipo de documento.",
                    error_field="tipo_documento_id",
                )
            if not archivo:
                raise ImportarMovimientosFacturacionError(
                    message="Falta el archivo Excel.",
                    solution="Adjunte un archivo .xlsx generado desde la plantilla.",
                )
            if not archivo.name.lower().endswith(".xlsx"):
                raise ImportarMovimientosFacturacionError(
                    message="El archivo debe ser Excel (.xlsx).",
                )
            resultado = ImportarMovimientosFacturacionService.validar_archivo(
                request.user, int(tipo_id), archivo
            )
            return Response(
                {"message": "Validación completada", "data": resultado},
                status=status.HTTP_200_OK,
            )
        except ImportarMovimientosFacturacionError as exc:
            return Response(exc.detail, status=exc.status_code)
        except ValueError as exc:
            return Response(
                {"message": str(exc), "errors": [{"message": str(exc)}]},
                status=status.HTTP_400_BAD_REQUEST,
            )

    @action(
        detail=False,
        methods=["post"],
        url_path="importar-async",
        permission_classes=[
            get_dynamic_permissions(["inventory.add_documento"], methods=["POST"])
        ],
    )
    def importar_async(self, request):
        """
        Encola importación en background; notifica por WebSocket al terminar.
        """
        try:
            tipo_id = request.data.get("tipo_documento_id")
            archivo = self._archivo_desde_request(request)
            if not tipo_id:
                raise ImportarMovimientosFacturacionError(
                    message="Falta el tipo de documento.",
                    error_field="tipo_documento_id",
                )
            if not archivo:
                raise ImportarMovimientosFacturacionError(
                    message="Falta el archivo Excel.",
                )
            if not archivo.name.lower().endswith(".xlsx"):
                raise ImportarMovimientosFacturacionError(
                    message="El archivo debe ser Excel (.xlsx).",
                )
            job = ImportarMovimientosFacturacionJobService.iniciar(
                request.user,
                int(tipo_id),
                archivo,
                archivo.name,
            )
            return Response(
                {
                    "message": (
                        "Importación iniciada. Puede seguir trabajando; "
                        "le avisaremos al finalizar."
                    ),
                    "data": {
                        "job_id": str(job.id),
                        "estado": job.estado,
                    },
                },
                status=status.HTTP_202_ACCEPTED,
            )
        except ImportarMovimientosFacturacionError as exc:
            return Response(exc.detail, status=exc.status_code)
        except ValueError as exc:
            return Response(
                {"message": str(exc), "errors": [{"message": str(exc)}]},
                status=status.HTTP_400_BAD_REQUEST,
            )

    @action(
        detail=False,
        methods=["get"],
        url_path=r"estado/(?P<job_id>[0-9a-f-]{36})",
        permission_classes=[
            get_dynamic_permissions(["inventory.view_documento"], methods=["GET"])
        ],
    )
    def estado_importacion(self, request, job_id=None):
        try:
            data = ImportarMovimientosFacturacionJobService.obtener_estado(
                request.user, job_id
            )
            return Response({"message": "Estado de importación", "data": data})
        except ImportarMovimientosFacturacionJob.DoesNotExist:
            return Response(
                {"message": "Importación no encontrada."},
                status=status.HTTP_404_NOT_FOUND,
            )
        except ImportarMovimientosFacturacionError as exc:
            return Response(exc.detail, status=exc.status_code)

    @action(
        detail=False,
        methods=["post"],
        url_path="importar",
        permission_classes=[
            get_dynamic_permissions(["inventory.add_documento"], methods=["POST"])
        ],
    )
    def importar(self, request):
        try:
            tipo_id = request.data.get("tipo_documento_id")
            archivo = self._archivo_desde_request(request)
            grupos = request.data.get("grupos_seleccionados") or []
            if isinstance(grupos, str):
                import json

                try:
                    grupos = json.loads(grupos)
                except json.JSONDecodeError as exc:
                    raise ImportarMovimientosFacturacionError(
                        message="grupos_seleccionados no es JSON válido.",
                        error_field="grupos_seleccionados",
                    ) from exc
            if not tipo_id:
                raise ImportarMovimientosFacturacionError(
                    message="Falta el tipo de documento.",
                    error_field="tipo_documento_id",
                )
            if not archivo:
                raise ImportarMovimientosFacturacionError(
                    message="Falta el archivo Excel.",
                )
            if not archivo.name.lower().endswith(".xlsx"):
                raise ImportarMovimientosFacturacionError(
                    message="El archivo debe ser Excel (.xlsx).",
                )
            resultado = ImportarMovimientosFacturacionService.importar_grupos(
                request.user,
                int(tipo_id),
                archivo,
                list(grupos),
            )
            return Response(
                {"message": "Importación completada", "data": resultado},
                status=status.HTTP_200_OK,
            )
        except ImportarMovimientosFacturacionError as exc:
            return Response(exc.detail, status=exc.status_code)
        except ValueError as exc:
            return Response(
                {"message": str(exc), "errors": [{"message": str(exc)}]},
                status=status.HTTP_400_BAD_REQUEST,
            )
