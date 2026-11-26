from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.common.errors.errores_periodo import PeriodoClosedError, PeriodoNotFoundError
from ewoa.pos.errors.errores_control_diario import (
    PosControlDiarioCierreBloqueadoError,
    PosControlDiarioDatosError,
    PosControlDiarioDiaCerradoError,
    PosControlDiarioDiaExistenteError,
    PosControlDiarioDiaPrevioAperturadoError,
    PosControlDiarioPermissionError,
    PosControlDiarioReaperturaYaAperturadoError,
)
from ewoa.pos.services.control_diario_services import PosControlDiarioService


class PosControlDiarioReabrirView(APIView):
    """
    POST /api/pos/control-diario/reabrir/
    Re-apertura del último día cerrado para la bodega del usuario.

    Permiso Django: `pos.reaperturar_dia_poscontroldiario`.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request, *args, **kwargs):
        try:
            payload = PosControlDiarioService.reaperturar_dia(
                request.user, request.data
            )
            return Response(
                {"message": "Día re-aperturado exitosamente", "data": payload},
                status=status.HTTP_200_OK,
            )
        except (
            PosControlDiarioPermissionError,
            PosControlDiarioDatosError,
            PosControlDiarioReaperturaYaAperturadoError,
            PeriodoNotFoundError,
            PeriodoClosedError,
        ) as exc:
            return Response(exc.detail, status=exc.status_code)


class PosControlDiarioCerrarValidarView(APIView):
    """
    POST /api/pos/control-diario/cerrar/validar/
    Ejecuta las mismas validaciones que el cierre (incl. bloqueos) sin cerrar el día.

    Permiso Django: `pos.cerrar_dia_poscontroldiario`.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request, *args, **kwargs):
        try:
            payload = PosControlDiarioService.validar_cierre_dia(
                request.user, request.data
            )
            return Response(
                {"message": "Validación de cierre exitosa", "data": payload},
                status=status.HTTP_200_OK,
            )
        except (
            PosControlDiarioPermissionError,
            PosControlDiarioDatosError,
            PosControlDiarioDiaCerradoError,
            PosControlDiarioCierreBloqueadoError,
            PeriodoNotFoundError,
            PeriodoClosedError,
        ) as exc:
            return Response(exc.detail, status=exc.status_code)


class PosControlDiarioCerrarView(APIView):
    """
    POST /api/pos/control-diario/cerrar/
    Cierra el día operativo para la bodega del usuario.

    Permiso Django: `pos.cerrar_dia_poscontroldiario`.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request, *args, **kwargs):
        try:
            payload = PosControlDiarioService.cerrar_dia(request.user, request.data)
            return Response(
                {"message": "Día cerrado exitosamente", "data": payload},
                status=status.HTTP_200_OK,
            )
        except (
            PosControlDiarioPermissionError,
            PosControlDiarioDatosError,
            PosControlDiarioDiaCerradoError,
            PosControlDiarioCierreBloqueadoError,
            PeriodoNotFoundError,
            PeriodoClosedError,
        ) as exc:
            return Response(exc.detail, status=exc.status_code)


class PosControlDiarioContextoView(APIView):
    """
    GET /api/pos/control-diario/contexto/
    Fecha de sistema, bodega del usuario y último control (para sugerencias UX).

    Lectura permitida con `pos.view_poscontroldiario` o con cualquiera de los permisos
    de acción sobre el día: abrir, cerrar o reaperturar (`pos.abrir_dia_poscontroldiario`,
    `pos.cerrar_dia_poscontroldiario`, `pos.reaperturar_dia_poscontroldiario`).
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, *args, **kwargs):
        try:
            data = PosControlDiarioService.obtener_contexto_apertura(request.user)
            return Response(
                {"message": "Contexto apertura día", "data": data},
                status=status.HTTP_200_OK,
            )
        except (PosControlDiarioPermissionError,) as exc:
            return Response(exc.detail, status=exc.status_code)


class PosControlDiarioCuadreCajaView(APIView):
    """
    GET /api/pos/control-diario/cuadre-caja/
    Retorna resumen del cuadre de caja para el día abierto de la bodega del usuario.

    Permiso explícito: `pos.cuadre_caja_poscontroldiario`. También se admite quien ya
    pudiera consultar control diario (`pos.view_poscontroldiario` o permisos de abrir,
    cerrar o reaperturar día).
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, *args, **kwargs):
        try:
            data = PosControlDiarioService.obtener_cuadre_caja_dia_abierto(request.user)
            return Response(
                {"message": "Cuadre de caja del día abierto", "data": data},
                status=status.HTTP_200_OK,
            )
        except (
            PosControlDiarioPermissionError,
            PosControlDiarioDatosError,
        ) as exc:
            return Response(exc.detail, status=exc.status_code)


class PosControlDiarioView(APIView):
    """
    GET/POST /api/pos/control-diario/

    GET: query `fecha` o cuerpo JSON con `fecha` (se prioriza query string).
    POST: apertura de día (`fecha`, opcional `base_inicial`).

    Permisos Django (GET): `pos.view_poscontroldiario` o cualquiera de
    `pos.abrir_dia_poscontroldiario`, `pos.cerrar_dia_poscontroldiario`,
    `pos.reaperturar_dia_poscontroldiario` (misma regla que el contexto; el cuadre de
    caja usa además `pos.cuadre_caja_poscontroldiario`, ver endpoint cuadre-caja).

    Permiso Django (POST): `pos.abrir_dia_poscontroldiario`.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, *args, **kwargs):
        fecha = request.query_params.get("fecha")
        if fecha is None or (isinstance(fecha, str) and not fecha.strip()):
            fecha = request.data.get("fecha")
        try:
            data = PosControlDiarioService.listar_por_fecha(request.user, fecha)
            return Response(
                {"message": "Fechas Control Diario", "data": data},
                status=status.HTTP_200_OK,
            )
        except (
            PosControlDiarioPermissionError,
            PosControlDiarioDatosError,
        ) as exc:
            return Response(exc.detail, status=exc.status_code)

    def post(self, request, *args, **kwargs):
        try:
            payload = PosControlDiarioService.aperturar_dia(request.user, request.data)
            return Response(
                {"message": "Día aperturado exitosamente", "data": payload},
                status=status.HTTP_201_CREATED,
            )
        except (
            PosControlDiarioPermissionError,
            PosControlDiarioDatosError,
            PosControlDiarioDiaExistenteError,
            PosControlDiarioDiaPrevioAperturadoError,
            PeriodoNotFoundError,
            PeriodoClosedError,
        ) as exc:
            return Response(exc.detail, status=exc.status_code)
