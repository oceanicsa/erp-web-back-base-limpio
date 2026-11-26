"""
Lógica de negocio: consecutivo recibo ingreso POS.
"""

# pylint: disable=no-member

from decimal import Decimal

from django.db import IntegrityError

from ewoa.common.errors.errores_generales import AccionInvalidaError
from ewoa.common.services.delete_all_service import DeleteAllService
from ewoa.core.tenant_transaction import atomic_tenant
from ewoa.inventory.errors.errores_bodega import BodegaNotFoundError
from ewoa.inventory.models.bodega import Bodega
from ewoa.pos.errors.errores_consecutivo_recibo_ingreso import (
    PosConsecutivoReciboIngresoConsecutivoInvalidoError,
    PosConsecutivoReciboIngresoDeleteAllError,
    PosConsecutivoReciboIngresoDuplicadoBodegaError,
    PosConsecutivoReciboIngresoNotFoundError,
    PosConsecutivoReciboIngresoPermissionError,
    PosConsecutivoReciboIngresoRequiredFieldError,
)
from ewoa.pos.errors.errores_seccion_bodega import PosSeccionBodegaBodegaInactivaError
from ewoa.pos.models.recibos_ingreso_egreso import PosConsecutivoReciboIngreso
from ewoa.pos.serializers.consecutivo_recibo_ingreso import (
    PosConsecutivoReciboIngresoReadSerializer,
)
from ewoa.pos.utils.coercion import is_blank

PERMISO_ADICIONAR = "pos.add_posconsecutivoreciboingreso"
PERMISO_MODIFICAR = "pos.change_posconsecutivoreciboingreso"
PERMISO_ELIMINAR = "pos.delete_posconsecutivoreciboingreso"
PERMISO_VER = "pos.view_posconsecutivoreciboingreso"


class PosConsecutivoReciboIngresoService:
    """Servicio de consecutivos de recibo de ingreso (una fila por bodega)."""

    @staticmethod
    def validar_permisos(usuario, accion: str) -> None:
        if not usuario.is_authenticated:
            raise PosConsecutivoReciboIngresoPermissionError()

        mapa = {
            "crear": PERMISO_ADICIONAR,
            "leer": PERMISO_VER,
            "actualizar": PERMISO_MODIFICAR,
            "eliminar": PERMISO_ELIMINAR,
        }
        permiso = mapa.get(accion)
        if permiso and not usuario.has_perm(permiso):
            raise PosConsecutivoReciboIngresoPermissionError()

    @staticmethod
    def _esta_vacio(valor) -> bool:
        return is_blank(valor)

    @staticmethod
    def _parsear_entero_no_negativo(valor) -> int:
        try:
            d = Decimal(str(valor))
        except (TypeError, ValueError, ArithmeticError):
            raise PosConsecutivoReciboIngresoConsecutivoInvalidoError() from None
        if d != d.to_integral_value() or d < 0:
            raise PosConsecutivoReciboIngresoConsecutivoInvalidoError()
        try:
            return int(d)
        except (TypeError, ValueError, OverflowError):
            raise PosConsecutivoReciboIngresoConsecutivoInvalidoError() from None

    @staticmethod
    def _obtener_bodega_existente_y_activa(bodega_id: int) -> Bodega:
        bodega = Bodega.objects.filter(id=bodega_id).first()
        if not bodega:
            raise BodegaNotFoundError()
        if not bodega.activo:
            raise PosSeccionBodegaBodegaInactivaError()
        return bodega

    @staticmethod
    def _serializar_consecutivo(
        consecutivo: PosConsecutivoReciboIngreso,
    ) -> dict:
        return PosConsecutivoReciboIngresoReadSerializer(consecutivo).data

    @staticmethod
    def _respuesta_exitosa(
        mensaje: str, consecutivo: PosConsecutivoReciboIngreso
    ) -> dict:
        return {
            "message": mensaje,
            "data": PosConsecutivoReciboIngresoService._serializar_consecutivo(
                consecutivo
            ),
        }

    @staticmethod
    def _recargar_consecutivo_con_bodega(
        consecutivo: PosConsecutivoReciboIngreso,
    ) -> PosConsecutivoReciboIngreso:
        """Evita consultas N+1 al armar bodega_desc en el serializer."""
        return PosConsecutivoReciboIngreso.objects.select_related("bodega").get(
            pk=consecutivo.pk
        )

    @staticmethod
    @atomic_tenant
    def crear(usuario, datos: dict) -> dict:
        PosConsecutivoReciboIngresoService.validar_permisos(usuario, "crear")

        if PosConsecutivoReciboIngresoService._esta_vacio(datos.get("bodega")):
            raise PosConsecutivoReciboIngresoRequiredFieldError(campo="bodega")
        if datos.get("consecutivo") is None or (
            isinstance(datos.get("consecutivo"), str)
            and not str(datos["consecutivo"]).strip()
        ):
            raise PosConsecutivoReciboIngresoRequiredFieldError(campo="consecutivo")

        try:
            bodega_id = int(datos["bodega"])
        except (TypeError, ValueError):
            raise PosConsecutivoReciboIngresoRequiredFieldError(
                campo="bodega"
            ) from None

        valor_consecutivo = (
            PosConsecutivoReciboIngresoService._parsear_entero_no_negativo(
                datos["consecutivo"]
            )
        )

        PosConsecutivoReciboIngresoService._obtener_bodega_existente_y_activa(bodega_id)

        if PosConsecutivoReciboIngreso.objects.filter(bodega_id=bodega_id).exists():
            raise PosConsecutivoReciboIngresoDuplicadoBodegaError()

        try:
            consecutivo = PosConsecutivoReciboIngreso.objects.create(
                bodega_id=bodega_id,
                consecutivo=valor_consecutivo,
            )
        except IntegrityError:
            raise PosConsecutivoReciboIngresoDuplicadoBodegaError() from None

        consecutivo = (
            PosConsecutivoReciboIngresoService._recargar_consecutivo_con_bodega(
                consecutivo
            )
        )
        return PosConsecutivoReciboIngresoService._respuesta_exitosa(
            "Consecutivo creado exitosamente", consecutivo
        )

    @staticmethod
    @atomic_tenant
    def actualizar(usuario, id_consecutivo: int, datos: dict) -> dict:
        PosConsecutivoReciboIngresoService.validar_permisos(usuario, "actualizar")

        if datos.get("consecutivo") is None or (
            isinstance(datos.get("consecutivo"), str)
            and not str(datos["consecutivo"]).strip()
        ):
            raise PosConsecutivoReciboIngresoRequiredFieldError(campo="consecutivo")

        try:
            consecutivo = (
                PosConsecutivoReciboIngreso.objects.select_for_update()
                .select_related("bodega")
                .get(id=id_consecutivo)
            )
        except PosConsecutivoReciboIngreso.DoesNotExist:
            raise PosConsecutivoReciboIngresoNotFoundError()

        valor_consecutivo = (
            PosConsecutivoReciboIngresoService._parsear_entero_no_negativo(
                datos["consecutivo"]
            )
        )
        consecutivo.consecutivo = valor_consecutivo
        consecutivo.save(update_fields=["consecutivo", "updated_at"])
        consecutivo = (
            PosConsecutivoReciboIngresoService._recargar_consecutivo_con_bodega(
                consecutivo
            )
        )
        return PosConsecutivoReciboIngresoService._respuesta_exitosa(
            "Consecutivo modificado exitosamente", consecutivo
        )

    @staticmethod
    @atomic_tenant
    def eliminar(usuario, id_consecutivo: int) -> dict:
        PosConsecutivoReciboIngresoService.validar_permisos(usuario, "eliminar")

        try:
            consecutivo = (
                PosConsecutivoReciboIngreso.objects.select_for_update()
                .select_related("bodega")
                .get(id=id_consecutivo)
            )
        except PosConsecutivoReciboIngreso.DoesNotExist:
            raise PosConsecutivoReciboIngresoNotFoundError()

        carga_util = PosConsecutivoReciboIngresoService._serializar_consecutivo(
            consecutivo
        )
        consecutivo.delete()
        return {
            "message": "Consecutivo eliminado exitosamente",
            "data": carga_util,
        }

    @staticmethod
    def delete_all(request):
        """
        Eliminación masiva con `DeleteAllService` (mismo criterio que Ciudad).
        Respeta permisos, excluye filas referenciadas por otras tablas y registra log.
        """
        try:
            return DeleteAllService.delete_all_safe(
                model_class=PosConsecutivoReciboIngreso,
                user=request.user,
                permission_name="pos.delete_posconsecutivoreciboingreso",
                model_name_plural="consecutivos recibo ingreso POS",
                request=request,
            )
        except AccionInvalidaError:
            raise PosConsecutivoReciboIngresoPermissionError()
        except Exception as exc:
            raise PosConsecutivoReciboIngresoDeleteAllError(
                mensaje=str(exc),
                solucion="Verifique que no haya consecutivos en uso e intente nuevamente",
            ) from exc

    @staticmethod
    def obtener_por_id(usuario, id_consecutivo: int) -> dict:
        PosConsecutivoReciboIngresoService.validar_permisos(usuario, "leer")
        try:
            consecutivo = PosConsecutivoReciboIngreso.objects.select_related(
                "bodega"
            ).get(id=id_consecutivo)
        except PosConsecutivoReciboIngreso.DoesNotExist:
            raise PosConsecutivoReciboIngresoNotFoundError()
        return {
            "message": "Información Consecutivo Recibos Ingreso",
            "data": PosConsecutivoReciboIngresoReadSerializer(consecutivo).data,
        }
