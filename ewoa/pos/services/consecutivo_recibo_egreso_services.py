"""
Lógica de negocio: consecutivo recibo egreso POS.
"""

# pylint: disable=no-member

from decimal import Decimal

from django.db import IntegrityError

from ewoa.common.errors.errores_generales import AccionInvalidaError
from ewoa.common.services.delete_all_service import DeleteAllService
from ewoa.core.tenant_transaction import atomic_tenant
from ewoa.inventory.errors.errores_bodega import BodegaNotFoundError
from ewoa.inventory.models.bodega import Bodega
from ewoa.pos.errors.errores_consecutivo_recibo_egreso import (
    PosConsecutivoReciboEgresoConsecutivoInvalidoError,
    PosConsecutivoReciboEgresoDeleteAllError,
    PosConsecutivoReciboEgresoDuplicadoBodegaError,
    PosConsecutivoReciboEgresoNotFoundError,
    PosConsecutivoReciboEgresoPermissionError,
    PosConsecutivoReciboEgresoRequiredFieldError,
)
from ewoa.pos.errors.errores_seccion_bodega import PosSeccionBodegaBodegaInactivaError
from ewoa.pos.models.recibos_ingreso_egreso import PosConsecutivoReciboEgreso
from ewoa.pos.serializers.consecutivo_recibo_egreso import (
    PosConsecutivoReciboEgresoReadSerializer,
)
from ewoa.pos.utils.coercion import is_blank

PERMISO_ADICIONAR = "pos.add_posconsecutivoreciboegreso"
PERMISO_MODIFICAR = "pos.change_posconsecutivoreciboegreso"
PERMISO_ELIMINAR = "pos.delete_posconsecutivoreciboegreso"
PERMISO_VER = "pos.view_posconsecutivoreciboegreso"


class PosConsecutivoReciboEgresoService:
    """Servicio de consecutivos de recibo de egreso (una fila por bodega)."""

    @staticmethod
    def validar_permisos(usuario, accion: str) -> None:
        if not usuario.is_authenticated:
            raise PosConsecutivoReciboEgresoPermissionError()

        mapa = {
            "crear": PERMISO_ADICIONAR,
            "leer": PERMISO_VER,
            "actualizar": PERMISO_MODIFICAR,
            "eliminar": PERMISO_ELIMINAR,
        }
        permiso = mapa.get(accion)
        if permiso and not usuario.has_perm(permiso):
            raise PosConsecutivoReciboEgresoPermissionError()

    @staticmethod
    def _esta_vacio(valor) -> bool:
        return is_blank(valor)

    @staticmethod
    def _parsear_entero_no_negativo(valor) -> int:
        try:
            d = Decimal(str(valor))
        except (TypeError, ValueError, ArithmeticError):
            raise PosConsecutivoReciboEgresoConsecutivoInvalidoError() from None
        if d != d.to_integral_value() or d < 0:
            raise PosConsecutivoReciboEgresoConsecutivoInvalidoError()
        try:
            return int(d)
        except (TypeError, ValueError, OverflowError):
            raise PosConsecutivoReciboEgresoConsecutivoInvalidoError() from None

    @staticmethod
    def _obtener_bodega_existente_y_activa(bodega_id: int) -> Bodega:
        bodega = Bodega.objects.filter(id=bodega_id).first()
        if not bodega:
            raise BodegaNotFoundError()
        if not bodega.activo:
            raise PosSeccionBodegaBodegaInactivaError()
        return bodega

    @staticmethod
    def _serializar_consecutivo(consecutivo: PosConsecutivoReciboEgreso) -> dict:
        return PosConsecutivoReciboEgresoReadSerializer(consecutivo).data

    @staticmethod
    def _respuesta_exitosa(
        mensaje: str, consecutivo: PosConsecutivoReciboEgreso
    ) -> dict:
        return {
            "message": mensaje,
            "data": PosConsecutivoReciboEgresoService._serializar_consecutivo(
                consecutivo
            ),
        }

    @staticmethod
    def _recargar_consecutivo_con_bodega(
        consecutivo: PosConsecutivoReciboEgreso,
    ) -> PosConsecutivoReciboEgreso:
        return PosConsecutivoReciboEgreso.objects.select_related("bodega").get(
            pk=consecutivo.pk
        )

    @staticmethod
    @atomic_tenant
    def crear(usuario, datos: dict) -> dict:
        PosConsecutivoReciboEgresoService.validar_permisos(usuario, "crear")

        if PosConsecutivoReciboEgresoService._esta_vacio(datos.get("bodega")):
            raise PosConsecutivoReciboEgresoRequiredFieldError(campo="bodega")
        if datos.get("consecutivo") is None or (
            isinstance(datos.get("consecutivo"), str)
            and not str(datos["consecutivo"]).strip()
        ):
            raise PosConsecutivoReciboEgresoRequiredFieldError(campo="consecutivo")

        try:
            bodega_id = int(datos["bodega"])
        except (TypeError, ValueError):
            raise PosConsecutivoReciboEgresoRequiredFieldError(campo="bodega") from None

        valor_consecutivo = (
            PosConsecutivoReciboEgresoService._parsear_entero_no_negativo(
                datos["consecutivo"]
            )
        )

        PosConsecutivoReciboEgresoService._obtener_bodega_existente_y_activa(bodega_id)

        if PosConsecutivoReciboEgreso.objects.filter(bodega_id=bodega_id).exists():
            raise PosConsecutivoReciboEgresoDuplicadoBodegaError()

        try:
            consecutivo = PosConsecutivoReciboEgreso.objects.create(
                bodega_id=bodega_id,
                consecutivo=valor_consecutivo,
            )
        except IntegrityError:
            raise PosConsecutivoReciboEgresoDuplicadoBodegaError() from None

        consecutivo = (
            PosConsecutivoReciboEgresoService._recargar_consecutivo_con_bodega(
                consecutivo
            )
        )
        return PosConsecutivoReciboEgresoService._respuesta_exitosa(
            "Consecutivo creado exitosamente", consecutivo
        )

    @staticmethod
    @atomic_tenant
    def actualizar(usuario, id_consecutivo: int, datos: dict) -> dict:
        PosConsecutivoReciboEgresoService.validar_permisos(usuario, "actualizar")

        if datos.get("consecutivo") is None or (
            isinstance(datos.get("consecutivo"), str)
            and not str(datos["consecutivo"]).strip()
        ):
            raise PosConsecutivoReciboEgresoRequiredFieldError(campo="consecutivo")

        try:
            consecutivo = (
                PosConsecutivoReciboEgreso.objects.select_for_update()
                .select_related("bodega")
                .get(id=id_consecutivo)
            )
        except PosConsecutivoReciboEgreso.DoesNotExist:
            raise PosConsecutivoReciboEgresoNotFoundError()

        valor_consecutivo = (
            PosConsecutivoReciboEgresoService._parsear_entero_no_negativo(
                datos["consecutivo"]
            )
        )
        consecutivo.consecutivo = valor_consecutivo
        consecutivo.save(update_fields=["consecutivo", "updated_at"])
        consecutivo = (
            PosConsecutivoReciboEgresoService._recargar_consecutivo_con_bodega(
                consecutivo
            )
        )
        return PosConsecutivoReciboEgresoService._respuesta_exitosa(
            "Consecutivo modificado exitosamente", consecutivo
        )

    @staticmethod
    @atomic_tenant
    def eliminar(usuario, id_consecutivo: int) -> dict:
        PosConsecutivoReciboEgresoService.validar_permisos(usuario, "eliminar")

        try:
            consecutivo = (
                PosConsecutivoReciboEgreso.objects.select_for_update()
                .select_related("bodega")
                .get(id=id_consecutivo)
            )
        except PosConsecutivoReciboEgreso.DoesNotExist:
            raise PosConsecutivoReciboEgresoNotFoundError()

        carga_util = PosConsecutivoReciboEgresoService._serializar_consecutivo(
            consecutivo
        )
        consecutivo.delete()
        return {
            "message": "Consecutivo eliminado exitosamente",
            "data": carga_util,
        }

    @staticmethod
    def delete_all(request):
        try:
            return DeleteAllService.delete_all_safe(
                model_class=PosConsecutivoReciboEgreso,
                user=request.user,
                permission_name="pos.delete_posconsecutivoreciboegreso",
                model_name_plural="consecutivos recibo egreso POS",
                request=request,
            )
        except AccionInvalidaError:
            raise PosConsecutivoReciboEgresoPermissionError()
        except Exception as exc:
            raise PosConsecutivoReciboEgresoDeleteAllError(
                mensaje=str(exc),
                solucion="Verifique que no haya consecutivos en uso e intente nuevamente",
            ) from exc

    @staticmethod
    def obtener_por_id(usuario, id_consecutivo: int) -> dict:
        PosConsecutivoReciboEgresoService.validar_permisos(usuario, "leer")
        try:
            consecutivo = PosConsecutivoReciboEgreso.objects.select_related(
                "bodega"
            ).get(id=id_consecutivo)
        except PosConsecutivoReciboEgreso.DoesNotExist:
            raise PosConsecutivoReciboEgresoNotFoundError()
        return {
            "message": "Información Consecutivo Recibos Egreso",
            "data": PosConsecutivoReciboEgresoReadSerializer(consecutivo).data,
        }
