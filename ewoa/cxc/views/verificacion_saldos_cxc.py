"""API de verificación y corrección de saldos CxC (auditoría incluida)."""

from typing import Any, Dict, Optional, Tuple

from django.contrib.auth.models import AbstractUser
from django.db import connections
from rest_framework import status
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.core.services.company_db_resolver import get_company_db_name
from ewoa.cxc.errors.errores_catalogos_cxc import CxcCatalogoError
from ewoa.cxc.errors.errores_verificacion_saldos_cxc import (
    VerificacionSaldosCxcErrorInesperadoError,
    VerificacionSaldosCxcPeriodoCerradoError,
    VerificacionSaldosCxcPeriodoNoExisteError,
)
from ewoa.cxc.models.documento_saldo import DocumentoCxc
from ewoa.cxc.models.verificacion_saldo_cxc import CxcVerificacionSaldoEjecucion
from ewoa.cxc.serializers.verificacion_saldos_cxc import (
    CxcVerificacionSaldoEjecucionSerializer,
)
from ewoa.cxc.services.verificacion_saldos_cxc_service import (
    VerificacionSaldosCxcService,
)
from ewoa.utils.permissions import get_dynamic_permissions


def _resolver_db_alias(user: AbstractUser) -> Optional[str]:
    empresa = getattr(user, "empresa", None)
    if not empresa:
        return None
    db_alias = get_company_db_name(empresa.id)
    if not db_alias or db_alias not in connections:
        return None
    return db_alias


def _error_payload(
    code: str, message: str, solution: str, field: str
) -> Dict[str, Any]:
    return {
        "message": message,
        "errors": [
            {
                "code": code,
                "message": message,
                "solution": solution,
                "field": field,
            }
        ],
    }


def _db_alias_o_respuesta_error(request) -> Tuple[Optional[str], Optional[Response]]:
    db_alias = _resolver_db_alias(request.user)
    if not db_alias:
        return None, Response(
            _error_payload(
                "CXC_VER_SAL_008",
                "No se pudo resolver la base de datos de la empresa.",
                "Verifique la empresa del usuario y la configuración multiempresa.",
                "empresa",
            ),
            status=status.HTTP_400_BAD_REQUEST,
        )
    return db_alias, None


class CxcVerificacionEjecucionPagination(PageNumberPagination):
    """Listado de ejecuciones: ``page`` + ``limite`` (tamaño de página, máx. 200)."""

    page_size = 50
    page_query_param = "page"
    page_size_query_param = "limite"
    max_page_size = 200

    def get_paginated_response(self, data):
        return Response(
            {
                "message": "Ejecuciones de verificación CxC",
                "data": data,
                "count": self.page.paginator.count,
                "next": self.get_next_link(),
                "previous": self.get_previous_link(),
            },
            status=status.HTTP_200_OK,
        )


class VerificacionSaldosCxcBuscarDocumentosView(APIView):
    """GET: busca documentos CxC por prefijo/número para el autocomplete del modal.

    Query params:
      - q: texto de búsqueda (ej. "FE-7" o "FE")
      - limite: cantidad máxima de resultados (default 30)
    """

    permission_classes = [
        get_dynamic_permissions(["cxc.view_recibocaja"], methods=["GET"])
    ]

    def get(self, request):
        db_alias, err_resp = _db_alias_o_respuesta_error(request)
        if err_resp is not None:
            return err_resp

        q = (request.query_params.get("q") or "").strip()
        try:
            limite = min(int(request.query_params.get("limite", 30)), 100)
        except ValueError:
            limite = 30

        qs = DocumentoCxc.objects.using(db_alias).select_related("documento")

        if q:
            # Permite buscar "FE-7", "FE", "7"
            partes = q.split("-", 1)
            if len(partes) == 2:
                prefijo, numero = partes[0].strip(), partes[1].strip()
                if numero.isdigit():
                    qs = qs.filter(
                        documento__prefijo__iexact=prefijo,
                        documento__numero_documento__startswith=numero,
                    )
                else:
                    qs = qs.filter(documento__prefijo__icontains=prefijo)
            else:
                qs = qs.filter(documento__prefijo__icontains=q) | qs.filter(
                    documento__numero_documento__startswith=q
                )

        qs = qs.order_by("-documento__numero_documento")[:limite]

        data = [
            {
                "id": d.documento_id,
                "label": f"{d.documento.prefijo}-{d.documento.numero_documento}",
                "prefijo": d.documento.prefijo,
                "numero": d.documento.numero_documento,
            }
            for d in qs
        ]
        return Response({"data": data}, status=status.HTTP_200_OK)


class VerificacionSaldosCxcEjecutarView(APIView):
    """POST: ejecuta fn_verificar_saldos_cxc_detalle + fn_verificar_recalcular_saldos_cxc."""

    permission_classes = [
        get_dynamic_permissions(["cxc.change_recibocaja"], methods=["POST"])
    ]

    def post(self, request):
        try:
            result = VerificacionSaldosCxcService.ejecutar(request.user, request.data)
            return Response(result, status=status.HTTP_201_CREATED)
        except CxcCatalogoError as exc:
            return Response(exc.detail, status=exc.status_code)
        except (
            VerificacionSaldosCxcPeriodoNoExisteError,
            VerificacionSaldosCxcPeriodoCerradoError,
            VerificacionSaldosCxcErrorInesperadoError,
        ) as exc:
            return Response(exc.detail, status=exc.status_code)


class VerificacionSaldosCxcEjecucionListView(APIView):
    """GET: últimas ejecuciones registradas en la BD de la empresa (paginado)."""

    permission_classes = [
        get_dynamic_permissions(["cxc.view_recibocaja"], methods=["GET"])
    ]

    def get(self, request):
        db_alias, err_resp = _db_alias_o_respuesta_error(request)
        if err_resp is not None:
            return err_resp

        qs = CxcVerificacionSaldoEjecucion.objects.using(db_alias).order_by("-id")
        paginator = CxcVerificacionEjecucionPagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        serializer = CxcVerificacionSaldoEjecucionSerializer(page, many=True)
        return paginator.get_paginated_response(serializer.data)


class VerificacionSaldosCxcEjecucionDetailView(APIView):
    """GET: detalle de una ejecución por id."""

    permission_classes = VerificacionSaldosCxcEjecucionListView.permission_classes

    def get(self, request, pk: int):
        db_alias, err_resp = _db_alias_o_respuesta_error(request)
        if err_resp is not None:
            return err_resp

        obj = (
            CxcVerificacionSaldoEjecucion.objects.using(db_alias).filter(pk=pk).first()
        )
        if not obj:
            return Response(
                _error_payload(
                    "CXC_VER_SAL_404",
                    "Ejecución no encontrada.",
                    "Verifique que el identificador exista y pertenezca a la empresa seleccionada.",
                    "pk",
                ),
                status=status.HTTP_404_NOT_FOUND,
            )
        data = CxcVerificacionSaldoEjecucionSerializer(obj).data
        return Response(
            {"message": "Detalle verificación CxC", "data": data},
            status=status.HTTP_200_OK,
        )
