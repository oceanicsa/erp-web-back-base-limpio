"""
API — contabilización de nómina (reglas y proceso).
"""

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError
from ewoa.contabilidad.errors.errores_nomina_regla_contable import (
    NominaContabilizarEntradaInvalidaError,
    NominaContabilizarFechaError,
    NominaReglaContablePermissionError,
)
from ewoa.contabilidad.serializers.nomina_regla_contable import (
    NominaReglaContableSerializer,
)
from ewoa.contabilidad.services.nomina_contabilidad_catalogo_service import (
    NominaContabilidadCatalogoService,
)
from ewoa.contabilidad.services.nomina_contabilizar_service import (
    NominaContabilizarService,
)
from ewoa.contabilidad.services.nomina_regla_contable_service import (
    NominaReglaContableService,
)

_ERRORES = (
    ContabilidadError,
    NominaReglaContablePermissionError,
    NominaContabilizarEntradaInvalidaError,
    NominaContabilizarFechaError,
)


class NominaReglaContableListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            NominaReglaContableService.validar_permiso_ver(user=request.user)
        except NominaReglaContablePermissionError as error:
            return Response(error.detail, status=error.status_code)
        bloque = request.query_params.get("bloque")
        solo = request.query_params.get("solo_pendientes") in ("1", "true", "yes")
        qs = NominaReglaContableService.queryset_listado(
            bloque=bloque, solo_pendientes=solo
        )
        data = NominaReglaContableSerializer(qs, many=True).data
        return Response(
            {
                "message": "Reglas de contabilización de nómina",
                "data": data,
                "resumen": NominaReglaContableService.resumen(),
            },
            status=status.HTTP_200_OK,
        )

    def post(self, request):
        try:
            regla = NominaReglaContableService.guardar(request.user, request.data)
        except _ERRORES as error:
            return Response(error.detail, status=error.status_code)
        return Response(
            {
                "message": "Regla guardada",
                "data": NominaReglaContableSerializer(regla).data,
            },
            status=status.HTTP_200_OK,
        )


class NominaReglaContableCatalogoView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            NominaReglaContableService.validar_permiso_ver(user=request.user)
        except NominaReglaContablePermissionError as error:
            return Response(error.detail, status=error.status_code)
        esperadas = NominaContabilidadCatalogoService.reglas_esperadas()
        payload = [
            {
                "bloque": e.bloque,
                "codigo_concepto": e.codigo_concepto,
                "tipo_regla": e.tipo_regla,
                "nombre": e.nombre,
                "nomina_concepto_id": e.nomina_concepto_id,
            }
            for e in esperadas
        ]
        return Response(
            {"message": "Catálogo de reglas esperadas", "data": payload},
            status=status.HTTP_200_OK,
        )


class NominaContabilizarCandidatasView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            NominaReglaContableService.validar_permiso_ver(user=request.user)
            NominaContabilizarService.validar_modulo(request.user)
        except _ERRORES as error:
            return Response(error.detail, status=error.status_code)
        return Response(
            {
                "message": "Nóminas por contabilizar",
                "data": NominaContabilizarService.listar_candidatas(),
            },
            status=status.HTTP_200_OK,
        )


class NominaContabilizarPreviewView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        try:
            ids = NominaContabilizarService.parse_encabezado_ids(
                request.data.get("encabezado_ids") or []
            )
            fecha = NominaContabilizarService.parse_fecha_contable(
                request.data.get("fecha_contable"),
                requerida=False,
            )
            data = NominaContabilizarService.preview(
                request.user,
                encabezado_ids=ids,
                fecha_contable=fecha,
            )
        except _ERRORES as error:
            return Response(error.detail, status=error.status_code)
        return Response(
            {"message": "Vista previa asientos nómina", "data": data},
            status=status.HTTP_200_OK,
        )


class NominaContabilizarEjecutarView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        try:
            ids = NominaContabilizarService.parse_encabezado_ids(
                request.data.get("encabezado_ids") or []
            )
            fecha = NominaContabilizarService.parse_fecha_contable(
                request.data.get("fecha_contable"),
                requerida=True,
            )
            data = NominaContabilizarService.encolar(
                request.user,
                encabezado_ids=ids,
                fecha_contable=fecha,
            )
        except _ERRORES as error:
            return Response(error.detail, status=error.status_code)
        return Response(
            {"message": "Contabilización de nómina encolada", "data": data},
            status=status.HTTP_200_OK,
        )
