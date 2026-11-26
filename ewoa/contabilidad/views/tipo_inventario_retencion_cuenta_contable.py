"""API — tipos inventario / retenciones / cuentas contables."""

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from ewoa.contabilidad.errors.errores_contabilidad import (
    PlanDeCuentasInactivaError,
    PlanDeCuentasNoEncontradaError,
    PlanDeCuentasTipoMovimientoRequeridaError,
)
from ewoa.contabilidad.errors.errores_tipo_inventario_retencion_cuenta_contable import (
    TipoInventarioRetencionCuentaContableDatoRequeridoError,
    TipoInventarioRetencionCuentaContableDatosInvalidosError,
    TipoInventarioRetencionCuentaContableEnUsoError,
    TipoInventarioRetencionCuentaContableNoEncontradaError,
    TipoInventarioRetencionCuentaContablePermissionError,
)
from ewoa.contabilidad.models.tipo_inventario_retencion_cuenta_contable import (
    TipoInventarioRetencionCuentaContable,
)
from ewoa.contabilidad.serializers.tipo_inventario_retencion_cuenta_contable import (
    TipoInventarioRetencionCuentaContableSerializer,
    TipoInventarioRetencionCuentaContableWriteSerializer,
)
from ewoa.contabilidad.services.tipo_inventario_retencion_cuenta_contable_service import (
    TipoInventarioRetencionCuentaContableService,
)
from ewoa.core.utils.exporter_excel_pdf import exportar_desde_request
from ewoa.core.utils.viewsets import CustomModelViewSet
from ewoa.inventory.errors.errores_grupo import GrupoInactivoError, GrupoNotFoundError
from ewoa.inventory.errors.errores_tipo_inventario import (
    TipoInventarioInactiveError,
    TipoInventarioNotFoundError,
)
from ewoa.utils.permissions import get_dynamic_permissions

_MENSAJE_OK = "Tipo Inventario - Retenciones - Cuentas contables"

_ERRORES_ESCRITURA = (
    TipoInventarioRetencionCuentaContablePermissionError,
    TipoInventarioRetencionCuentaContableDatoRequeridoError,
    TipoInventarioRetencionCuentaContableDatosInvalidosError,
    TipoInventarioRetencionCuentaContableNoEncontradaError,
    TipoInventarioNotFoundError,
    TipoInventarioInactiveError,
    GrupoNotFoundError,
    GrupoInactivoError,
    PlanDeCuentasNoEncontradaError,
    PlanDeCuentasInactivaError,
    PlanDeCuentasTipoMovimientoRequeridaError,
)


class TipoInventarioRetencionCuentaContableViewSet(
    CustomModelViewSet,
    viewsets.ModelViewSet,
):
    serializer_class = TipoInventarioRetencionCuentaContableSerializer
    queryset = TipoInventarioRetencionCuentaContable.objects.all()
    service_class = TipoInventarioRetencionCuentaContableService
    permission_error_class = TipoInventarioRetencionCuentaContablePermissionError

    def get_queryset(self):
        return TipoInventarioRetencionCuentaContable.objects.select_related("grupo")

    def _validar_filtro_entero(
        self,
        request,
        parametro: str,
        *,
        mensaje: str,
        field: str,
    ) -> int | None:
        valor = request.query_params.get(parametro)
        if valor in (None, ""):
            return None
        try:
            return int(valor)
        except (TypeError, ValueError) as exc:
            raise TipoInventarioRetencionCuentaContableDatosInvalidosError(
                message=mensaje,
                field=field,
            ) from exc

    def _filtro_clase_documento(self, request) -> int | None:
        return self._validar_filtro_entero(
            request,
            "clase_documento",
            mensaje="El filtro de clase de documento no es válido.",
            field="clase_documento",
        )

    def _validar_payload_escritura(self, data: dict, *, requiere_clase: bool) -> dict:
        """Solo forma DRF; reglas de negocio → servicio."""
        serializer = TipoInventarioRetencionCuentaContableWriteSerializer(
            data=data,
            context={"requiere_clase": requiere_clase},
        )
        if not serializer.is_valid():
            campo, mensaje = self._primer_error_serializer(serializer.errors)
            campos_requeridos = {
                "clase_documento",
                "grupos_producto",
                "grupo_producto",
            }
            msg = mensaje.lower()
            if campo.split(".")[-1] in campos_requeridos and (
                "required" in msg
                or "requerido" in msg
                or "obligatorio" in msg
                or "may not be empty" in msg
                or "no puede estar vacío" in msg
                or "no puede estar vacio" in msg
            ):
                raise TipoInventarioRetencionCuentaContableDatoRequeridoError(
                    field=campo.split(".")[-1]
                )
            raise TipoInventarioRetencionCuentaContableDatosInvalidosError(
                message=mensaje,
                field=campo,
            )
        return serializer.validated_data

    @staticmethod
    def _primer_error_serializer(errors, prefix: str = "") -> tuple[str, str]:
        """Aplana errores anidados de DRF a (campo, mensaje)."""
        if not isinstance(errors, dict) or not errors:
            return prefix or "grupos_producto", "Los datos enviados no son válidos."

        for campo, valor in errors.items():
            if isinstance(valor, list) and valor:
                if campo == "grupos_producto":
                    for index, item in enumerate(valor):
                        if isinstance(item, dict):
                            subcampo, mensaje = (
                                TipoInventarioRetencionCuentaContableViewSet._primer_error_serializer(
                                    item,
                                    prefix=f"grupos_producto.{index}",
                                )
                            )
                            return subcampo, mensaje
                        # Error del listado en sí (required / empty), no de un ítem.
                        return "grupos_producto", str(item)

                primero = valor[0]
                if isinstance(primero, dict):
                    subcampo, mensaje = (
                        TipoInventarioRetencionCuentaContableViewSet._primer_error_serializer(
                            primero,
                            prefix=prefix,
                        )
                    )
                    return subcampo, mensaje
                campo_completo = f"{prefix}.{campo}" if prefix else str(campo)
                return campo_completo, str(primero)
            if isinstance(valor, dict):
                sub_prefix = f"{prefix}.{campo}" if prefix else str(campo)
                return TipoInventarioRetencionCuentaContableViewSet._primer_error_serializer(
                    valor,
                    prefix=sub_prefix,
                )
            campo_completo = f"{prefix}.{campo}" if prefix else str(campo)
            return campo_completo, str(valor)
        return prefix or "grupos_producto", "Los datos enviados no son válidos."

    def list(self, request, *args, **kwargs):
        try:
            grupos = TipoInventarioRetencionCuentaContableService.listar_grupos(
                user=request.user,
                clase_documento=self._filtro_clase_documento(request),
            )
        except TipoInventarioRetencionCuentaContablePermissionError as error:
            return Response(error.detail, status=error.status_code)
        except TipoInventarioRetencionCuentaContableDatosInvalidosError as error:
            return Response(error.detail, status=error.status_code)

        grupo_filtro = request.query_params.get("grupo_producto")
        if grupo_filtro not in (None, ""):
            try:
                grupo_id = int(grupo_filtro)
            except (TypeError, ValueError):
                error = TipoInventarioRetencionCuentaContableDatosInvalidosError(
                    message="El filtro de grupo de producto no es válido.",
                    field="grupo_producto",
                )
                return Response(error.detail, status=error.status_code)
            grupos = [
                grupo
                for grupo in grupos
                if any(
                    item["grupo_producto"] == grupo_id
                    for item in grupo["grupos_producto"]
                )
            ]

        return Response(
            {"message": _MENSAJE_OK, "data": grupos},
            status=status.HTTP_200_OK,
        )

    def retrieve(self, request, *args, **kwargs):
        try:
            registro = TipoInventarioRetencionCuentaContableService.obtener(
                user=request.user,
                registro_id=int(kwargs["pk"]),
            )
        except TipoInventarioRetencionCuentaContablePermissionError as error:
            return Response(error.detail, status=error.status_code)
        except TipoInventarioRetencionCuentaContableNoEncontradaError as error:
            return Response(error.detail, status=error.status_code)

        return Response(
            {"message": _MENSAJE_OK, "data": registro},
            status=status.HTTP_200_OK,
        )

    def create(self, request, *args, **kwargs):
        try:
            payload = self._validar_payload_escritura(
                request.data,
                requiere_clase=True,
            )
            registro = (
                TipoInventarioRetencionCuentaContableService.guardar_configuracion(
                    user=request.user,
                    payload=payload,
                )
            )
        except _ERRORES_ESCRITURA as error:
            return Response(error.detail, status=error.status_code)

        return Response(
            {"message": _MENSAJE_OK, "data": registro},
            status=status.HTTP_201_CREATED,
        )

    def update(self, request, *args, **kwargs):
        kwargs.pop("partial", False)
        try:
            payload = self._validar_payload_escritura(
                request.data,
                requiere_clase=False,
            )
            registro = TipoInventarioRetencionCuentaContableService.modificar(
                user=request.user,
                registro_id=int(kwargs["pk"]),
                payload=payload,
            )
        except _ERRORES_ESCRITURA as error:
            return Response(error.detail, status=error.status_code)

        return Response(
            {"message": _MENSAJE_OK, "data": registro},
            status=status.HTTP_200_OK,
        )

    def partial_update(self, request, *args, **kwargs):
        return Response(
            {
                "message": "La actualización parcial no está soportada.",
                "errors": [
                    {
                        "code": "TINVRETE_006",
                        "message": (
                            "Use PUT con la configuración completa del grupo "
                            "(todos los grupos de producto y sus cuentas)."
                        ),
                        "solution": (
                            "Envíe el listado completo de grupos_producto "
                            "con las cuatro cuentas por cada grupo."
                        ),
                        "field": "grupos_producto",
                    }
                ],
            },
            status=status.HTTP_405_METHOD_NOT_ALLOWED,
        )

    def destroy(self, request, *args, **kwargs):
        try:
            registro = TipoInventarioRetencionCuentaContableService.eliminar(
                user=request.user,
                registro_id=int(kwargs["pk"]),
            )
        except (
            TipoInventarioRetencionCuentaContablePermissionError,
            TipoInventarioRetencionCuentaContableEnUsoError,
            TipoInventarioRetencionCuentaContableNoEncontradaError,
        ) as error:
            return Response(error.detail, status=error.status_code)

        return Response(
            {"message": _MENSAJE_OK, "data": registro},
            status=status.HTTP_200_OK,
        )

    @action(
        detail=False,
        methods=["get"],
        url_path="clases-documento",
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.view_tipoinventarioretencioncuentacontable"],
                methods=["GET"],
            )
        ],
    )
    def clases_documento(self, request):
        return Response(
            {
                "message": "Clases de documento",
                "data": TipoInventarioRetencionCuentaContableService.listar_clases_documento(),
                "regla_notas_retencion": (
                    TipoInventarioRetencionCuentaContableService.regla_notas_retencion()
                ),
                "regla_documento_soporte": (
                    TipoInventarioRetencionCuentaContableService.regla_documento_soporte()
                ),
            },
            status=status.HTTP_200_OK,
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.tipoinventarioretencioncuentacontable_export"],
                methods=["GET"],
            )
        ],
    )
    def exportar(self, request):
        TipoInventarioRetencionCuentaContableService.validar_permiso_ver(request.user)
        return exportar_desde_request(
            request,
            TipoInventarioRetencionCuentaContable,
            order_by="grupo__descripcion",
            tipo_export="excel",
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.tipoinventarioretencioncuentacontable_print"],
                methods=["GET"],
            )
        ],
    )
    def imprimir(self, request):
        TipoInventarioRetencionCuentaContableService.validar_permiso_ver(request.user)
        return exportar_desde_request(
            request,
            TipoInventarioRetencionCuentaContable,
            order_by="grupo__descripcion",
        )


TipoInventarioRetencionCuentaContableViewSet.delete_all.url_path = "delete-all"
