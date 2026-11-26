"""
API REST — borrador de impuestos (HU-BI-001).

Fase 1: parametrización de fórmulas PUC por casilla.
Fase 2: cálculo, previsualización editable y export PDF/Excel.

Base: ``/api/contabilidad/borrador-impuestos/``
"""

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.contabilidad.errors.errores_borrador_impuesto import (
    BorradorImpuestoCasillaNoEncontradaError,
    BorradorImpuestoCasillaNoParametrizableError,
    BorradorImpuestoDatoRequeridoError,
    BorradorImpuestoDatosInvalidosError,
    BorradorImpuestoDeclaracionDefinitivaError,
    BorradorImpuestoDeclaracionNoEncontradaError,
    BorradorImpuestoFormulaEvaluacionError,
    BorradorImpuestoFormulaInvalidaError,
    BorradorImpuestoIcaActividadNoEncontradaError,
    BorradorImpuestoPeriodoInvalidoError,
    BorradorImpuestoPermissionError,
)
from ewoa.contabilidad.serializers.borrador_impuesto import (
    BorradorImpuestoGuardarParametrizacionSerializer,
    BorradorImpuestoGuardarValoresSerializer,
    BorradorImpuestoIcaActividadActualizarSerializer,
    BorradorImpuestoIcaActividadCrearSerializer,
    BorradorImpuestoPeriodoSerializer,
)
from ewoa.contabilidad.services.borrador_impuesto_ica_actividad_service import (
    BorradorImpuestoIcaActividadService,
)
from ewoa.contabilidad.services.borrador_impuesto_informe_service import (
    BorradorImpuestoInformeService,
)
from ewoa.contabilidad.services.borrador_impuesto_parametrizacion_service import (
    BorradorImpuestoParametrizacionService,
)
from ewoa.contabilidad.services.borrador_impuesto_preview_service import (
    BorradorImpuestoPreviewService,
)


class BorradorImpuestoTiposView(APIView):
    """
    Lista los tipos de impuesto configurables.

    **GET** ``/api/contabilidad/borrador-impuestos/tipos/``
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            data = BorradorImpuestoParametrizacionService.listar_tipos_impuesto(
                request.user
            )
        except BorradorImpuestoPermissionError as error:
            return Response(error.detail, status=error.status_code)
        return Response(
            {"message": "Tipos de impuesto", "data": data},
            status=status.HTTP_200_OK,
        )


class BorradorImpuestoCasillasView(APIView):
    """
    Lista casillas del formulario DIAN con fórmulas guardadas (Fase 1).

    **GET** ``/api/contabilidad/borrador-impuestos/casillas/?tipo_impuesto={1|2|3}``
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        tipo_raw = request.query_params.get("tipo_impuesto")
        if tipo_raw in (None, ""):
            error = BorradorImpuestoDatoRequeridoError(field="tipo_impuesto")
            return Response(error.detail, status=error.status_code)
        try:
            data = BorradorImpuestoParametrizacionService.listar_casillas(
                request.user,
                tipo_impuesto=int(tipo_raw),
            )
        except (
            BorradorImpuestoPermissionError,
            BorradorImpuestoDatosInvalidosError,
            BorradorImpuestoDatoRequeridoError,
        ) as error:
            return Response(error.detail, status=error.status_code)
        except (TypeError, ValueError):
            error = BorradorImpuestoDatosInvalidosError(
                "El tipo de impuesto no es válido.",
                field="tipo_impuesto",
            )
            return Response(error.detail, status=error.status_code)

        return Response(
            {"message": "Casillas del formulario", "data": data},
            status=status.HTTP_200_OK,
        )


class BorradorImpuestoParametrizacionView(APIView):
    """
    Guarda fórmulas de parametrización en lote (Fase 1).

    **PUT** ``/api/contabilidad/borrador-impuestos/parametrizacion/``
    """

    permission_classes = [IsAuthenticated]

    def put(self, request):
        serializer = BorradorImpuestoGuardarParametrizacionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payload = serializer.validated_data
        try:
            data = BorradorImpuestoParametrizacionService.guardar_parametrizaciones(
                request.user,
                tipo_impuesto=payload["tipo_impuesto"],
                parametrizaciones=payload["parametrizaciones"],
            )
        except (
            BorradorImpuestoPermissionError,
            BorradorImpuestoDatoRequeridoError,
            BorradorImpuestoDatosInvalidosError,
            BorradorImpuestoCasillaNoEncontradaError,
            BorradorImpuestoCasillaNoParametrizableError,
            BorradorImpuestoFormulaInvalidaError,
        ) as error:
            return Response(error.detail, status=error.status_code)

        return Response(
            {"message": data.pop("message"), "data": data},
            status=status.HTTP_200_OK,
        )


class BorradorImpuestoPreviewCalcularView(APIView):
    """
    Calcula o recalcula la previsualización del período (Fase 2).

    **POST** ``/api/contabilidad/borrador-impuestos/preview/calcular/``
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = BorradorImpuestoPeriodoSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payload = serializer.validated_data
        try:
            data = BorradorImpuestoPreviewService.calcular(
                request.user,
                **payload,
            )
        except _ERRORES_PREVIEW as error:
            return Response(error.detail, status=error.status_code)
        return Response(
            {"message": data.pop("message"), "data": data},
            status=status.HTTP_200_OK,
        )


class BorradorImpuestoPreviewView(APIView):
    """
    Obtiene la previsualización persistida sin recalcular (Fase 2).

    **GET** ``/api/contabilidad/borrador-impuestos/preview/?tipo_impuesto=&anio=&mes=``
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        for campo in ("tipo_impuesto", "anio", "mes"):
            if request.query_params.get(campo) in (None, ""):
                error = BorradorImpuestoDatoRequeridoError(field=campo)
                return Response(error.detail, status=error.status_code)
        try:
            data = BorradorImpuestoPreviewService.obtener_preview(
                request.user,
                tipo_impuesto=int(request.query_params["tipo_impuesto"]),
                anio=int(request.query_params["anio"]),
                mes=int(request.query_params["mes"]),
            )
        except _ERRORES_PREVIEW as error:
            return Response(error.detail, status=error.status_code)
        except (TypeError, ValueError):
            error = BorradorImpuestoDatosInvalidosError(
                "Los parámetros del período no son válidos.",
                field="periodo",
            )
            return Response(error.detail, status=error.status_code)

        return Response(
            {"message": "Previsualización del borrador", "data": data},
            status=status.HTTP_200_OK,
        )


class BorradorImpuestoPreviewValoresView(APIView):
    """
    Guarda valores manuales en la previsualización (Fase 2).

    **PUT** ``/api/contabilidad/borrador-impuestos/preview/valores/``
    """

    permission_classes = [IsAuthenticated]

    def put(self, request):
        serializer = BorradorImpuestoGuardarValoresSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payload = serializer.validated_data
        try:
            data = BorradorImpuestoPreviewService.guardar_valores_manuales(
                request.user,
                tipo_impuesto=payload["tipo_impuesto"],
                anio=payload["anio"],
                mes=payload["mes"],
                valores=payload["valores"],
            )
        except _ERRORES_PREVIEW as error:
            return Response(error.detail, status=error.status_code)

        return Response(
            {"message": data.pop("message"), "data": data},
            status=status.HTTP_200_OK,
        )


class BorradorImpuestoDeclaracionesView(APIView):
    """
    Lista historial de borradores por tipo y/o año (Fase 2).

    **GET** ``/api/contabilidad/borrador-impuestos/declaraciones/``
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        tipo_raw = request.query_params.get("tipo_impuesto")
        anio_raw = request.query_params.get("anio")
        try:
            tipo = int(tipo_raw) if tipo_raw not in (None, "") else None
            anio = int(anio_raw) if anio_raw not in (None, "") else None
            data = BorradorImpuestoPreviewService.listar_declaraciones(
                request.user,
                tipo_impuesto=tipo,
                anio=anio,
            )
        except _ERRORES_PREVIEW as error:
            return Response(error.detail, status=error.status_code)
        except (TypeError, ValueError):
            error = BorradorImpuestoDatosInvalidosError(
                "Los filtros de consulta no son válidos.",
                field="filtros",
            )
            return Response(error.detail, status=error.status_code)

        return Response(
            {"message": "Declaraciones borrador de impuestos", "data": data},
            status=status.HTTP_200_OK,
        )


class BorradorImpuestoPreviewInformeView(APIView):
    """
    Exporta la previsualización (patrón Informes, Fase 2).

    **GET** ``/api/contabilidad/borrador-impuestos/preview/informe/?tipo_impuesto=&anio=&mes=&formato=json|pdf|excel``
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            formato = (request.query_params.get("formato") or "json").strip().lower()
            if formato == "pdf":
                return BorradorImpuestoInformeService.generar_pdf(
                    request.user,
                    request.query_params,
                    request=request,
                )
            if formato in ("excel", "xlsx"):
                return BorradorImpuestoInformeService.generar_excel(
                    request.user,
                    request.query_params,
                    request=request,
                )
            payload = BorradorImpuestoInformeService.generar_json(
                request.user,
                request.query_params,
            )
            return Response(payload, status=status.HTTP_200_OK)
        except _ERRORES_PREVIEW as error:
            return Response(error.detail, status=error.status_code)


class BorradorImpuestoIcaActividadesView(APIView):
    """
    Crea una fila de actividad ICA en el borrador del período.

    **POST** ``/api/contabilidad/borrador-impuestos/ica/actividades/``
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = BorradorImpuestoIcaActividadCrearSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payload = serializer.validated_data
        try:
            data = BorradorImpuestoIcaActividadService.crear_actividad(
                request.user,
                tipo_impuesto=payload["tipo_impuesto"],
                anio=payload["anio"],
                mes=payload["mes"],
                municipio=payload["municipio"],
                codigo_actividad=payload.get("codigo_actividad") or "",
                descripcion=payload.get("descripcion") or "",
            )
        except _ERRORES_PREVIEW as error:
            return Response(error.detail, status=error.status_code)
        return Response(
            {"message": data.pop("message"), "data": data},
            status=status.HTTP_201_CREATED,
        )


class BorradorImpuestoIcaActividadDetalleView(APIView):
    """
    Actualiza o elimina una actividad ICA.

    **PUT** ``/api/contabilidad/borrador-impuestos/ica/actividades/{id}/``
    **DELETE** ``/api/contabilidad/borrador-impuestos/ica/actividades/{id}/``
    """

    permission_classes = [IsAuthenticated]

    def put(self, request, actividad_id: int):
        serializer = BorradorImpuestoIcaActividadActualizarSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payload = serializer.validated_data
        try:
            data = BorradorImpuestoIcaActividadService.actualizar_actividad(
                request.user,
                actividad_id=actividad_id,
                municipio=payload.get("municipio"),
                codigo_actividad=payload.get("codigo_actividad"),
                descripcion=payload.get("descripcion"),
                orden=payload.get("orden"),
            )
        except _ERRORES_PREVIEW as error:
            return Response(error.detail, status=error.status_code)
        return Response(
            {"message": data.pop("message"), "data": data},
            status=status.HTTP_200_OK,
        )

    def delete(self, request, actividad_id: int):
        try:
            data = BorradorImpuestoIcaActividadService.eliminar_actividad(
                request.user,
                actividad_id=actividad_id,
            )
        except _ERRORES_PREVIEW as error:
            return Response(error.detail, status=error.status_code)
        return Response(
            {"message": data.pop("message"), "data": data},
            status=status.HTTP_200_OK,
        )


_ERRORES_PREVIEW = (
    BorradorImpuestoPermissionError,
    BorradorImpuestoDatoRequeridoError,
    BorradorImpuestoDatosInvalidosError,
    BorradorImpuestoPeriodoInvalidoError,
    BorradorImpuestoDeclaracionNoEncontradaError,
    BorradorImpuestoDeclaracionDefinitivaError,
    BorradorImpuestoCasillaNoEncontradaError,
    BorradorImpuestoFormulaEvaluacionError,
    BorradorImpuestoIcaActividadNoEncontradaError,
)
