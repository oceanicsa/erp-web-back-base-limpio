"""
Servicios para consecutivos y catálogos CxC.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Dict, Optional, Type

from django.db import IntegrityError, transaction
from django.db.models import F, OuterRef, Q, QuerySet, Subquery
from django.db.models.deletion import ProtectedError, RestrictedError

from ewoa.common.models.periodo import Periodo
from ewoa.common.models.tercero import Tercero
from ewoa.common.services.delete_all_service import DeleteAllService
from ewoa.cxc.errors.errores_catalogos_cxc import CxcCatalogoError
from ewoa.cxc.models import (
    BancoCaja,
    ConsecutivoNotaCreditoCxc,
    ConsecutivoReciboCxc,
    CuentaBancariaCaja,
    SaldoAnticipoTercero,
    SaldoCxc,
)
from ewoa.cxc.utils.tercero_documento_cxc import (
    q_documento_pertenece_tercero_cxc,
    tercero_cxc_desde_documento,
)
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.services.notas_cartera_origen import (
    ajuste_saldo_notas_hijas,
    notas_hijas_por_origen,
    payload_notas,
    se_lista_como_fila_cartera,
)
from ewoa.inventory.utils.cartera_importacion_externo import (
    extraer_referencia_importacion,
)
from ewoa.utils.date_utils import safe_parse_date


def saldo_cxc_a_fecha(documento_id: int, fecha_ref: date) -> Decimal | None:
    """Saldo de cartera a fecha: último SaldoCxc + ajuste de NC hijas.

    Misma regla que ``FacturasConSaldoService`` (grilla de recibos).
    """
    periodo = (
        SaldoCxc.objects.filter(documento_id=documento_id)
        .filter(
            Q(anio__lt=fecha_ref.year)
            | Q(anio=fecha_ref.year, mes__lte=fecha_ref.month)
        )
        .order_by("-anio", "-mes")
        .first()
    )
    if periodo is None:
        return None
    notas_map = notas_hijas_por_origen(
        [documento_id],
        "cxc_documento",
        fecha_hasta=fecha_ref,
    )
    ajuste = ajuste_saldo_notas_hijas(
        notas_map.get(documento_id, []),
        "cxc_documento",
    )
    return Decimal(periodo.saldo) + ajuste


def _cuenta_bancaria_tiene_uso_operativo(cuenta: CuentaBancariaCaja) -> bool:
    """
    True si la cuenta aparece en recibos CxC o egresos CxP.
    """
    if cuenta.recibos_detalle.exists():
        return True
    if cuenta.cxp_egresos_detalle.exists():
        return True
    return False


def _cuenta_bancaria_tiene_movimiento_contable(cuenta: CuentaBancariaCaja) -> bool:
    """True si la cuenta bancaria tiene PUC asociada con asientos CT no anulados.

    El vínculo es ``CuentaBancariaCajaCuentaContable`` → ``PlanDeCuentas`` →
    ``DocumentoCtItem``.
    """
    from ewoa.contabilidad.models.cuenta_bancaria_caja_cuenta_contable import (
        CuentaBancariaCajaCuentaContable,
    )
    from ewoa.contabilidad.models.documento_ct_item import DocumentoCtItem

    param = CuentaBancariaCajaCuentaContable.objects.filter(
        cuenta_bancaria_caja_id=cuenta.id
    ).first()
    if param is None:
        return False

    return DocumentoCtItem.objects.filter(
        cuenta_contable_id=param.cuenta_contable_id,
        documento__anulado=False,
    ).exists()


def _motivo_bloqueo_cuenta_bancaria(cuenta: CuentaBancariaCaja) -> Optional[str]:
    if _cuenta_bancaria_tiene_uso_operativo(cuenta):
        return "tiene recibos CxC o egresos CxP asociados"
    if _cuenta_bancaria_tiene_movimiento_contable(cuenta):
        return "tiene movimientos contables (asientos) en su cuenta PUC asociada"
    return None


def _motivo_bloqueo_banco(banco: BancoCaja) -> Optional[str]:
    cuentas = list(banco.cuentas.all())
    if not cuentas:
        return None
    for cuenta in cuentas:
        motivo = _motivo_bloqueo_cuenta_bancaria(cuenta)
        if motivo:
            return f"tiene cuentas bancarias en uso ({motivo})"
    return None


@dataclass(frozen=True)
class ConsecutivoConfig:
    model: Type
    permiso_prefijo: str
    titulo_plural: str
    titulo_detalle: str
    field: str
    code_permiso: str
    code_duplicado: str
    code_not_found: str
    code_validacion: str


class BaseConsecutivoCxcService:
    """
    Lógica común para consecutivos CxC por bodega.
    """

    config: ConsecutivoConfig

    @classmethod
    def _permiso(cls, action: str) -> str:
        return f"cxc.{action}_{cls.config.permiso_prefijo}"

    @classmethod
    def _validate_permissions(cls, user, action: str) -> None:
        if (
            not user
            or not user.is_authenticated
            or not user.has_perm(cls._permiso(action))
        ):
            raise CxcCatalogoError(
                code=cls.config.code_permiso,
                message="No tiene permiso.",
                solution="Solicite permisos al administrador del sistema.",
                field=cls.config.field,
                status_code=403,
            )

    @classmethod
    def _validar_bodega(cls, bodega_id: Optional[int]) -> Bodega:
        if not bodega_id:
            raise CxcCatalogoError(
                code=cls.config.code_validacion,
                message="El campo bodega es requerido.",
                solution="Seleccione una bodega válida.",
                field="bodega",
            )
        bodega = Bodega.objects.filter(id=bodega_id).first()
        if not bodega:
            raise CxcCatalogoError(
                code="BOD_003",
                message="Bodega no existe.",
                solution="Verifique la bodega seleccionada.",
                field="bodega",
            )
        if not getattr(bodega, "activo", False):
            raise CxcCatalogoError(
                code="BOD_007",
                message="Bodega inactiva.",
                solution="Seleccione una bodega activa.",
                field="bodega",
            )
        return bodega

    @classmethod
    def _validar_consecutivo(cls, consecutivo) -> int:
        try:
            value = int(consecutivo)
        except (TypeError, ValueError):
            value = None
        if value is None or value < 0:
            raise CxcCatalogoError(
                code=cls.config.code_validacion,
                message="El consecutivo debe ser entero mayor o igual a 0.",
                solution="Ingrese un consecutivo válido.",
                field="consecutivo",
            )
        return value

    @classmethod
    def create(cls, user, serializer) -> Dict:
        cls._validate_permissions(user, "add")
        data = serializer.initial_data
        cls._validar_bodega(data.get("bodega"))
        cls._validar_consecutivo(data.get("consecutivo"))
        serializer.is_valid(raise_exception=True)
        try:
            obj = serializer.save()
        except IntegrityError as exc:
            raise CxcCatalogoError(
                code=cls.config.code_duplicado,
                message="Bodega ya registra consecutivo.",
                solution="Edite el consecutivo existente para esta bodega.",
                field="bodega",
            ) from exc
        return {
            "message": "Consecutivo creado exitosamente",
            "data": serializer.__class__(obj).data,
        }

    @classmethod
    def update(cls, user, obj_id: int, serializer) -> Dict:
        cls._validate_permissions(user, "change")
        cls._validar_consecutivo(serializer.initial_data.get("consecutivo"))
        serializer.is_valid(raise_exception=True)
        obj = serializer.save()
        return {
            "message": "Consecutivo modificado exitosamente",
            "data": serializer.__class__(obj).data,
        }

    @classmethod
    def delete(cls, user, obj_id: int) -> Dict:
        cls._validate_permissions(user, "delete")
        obj = cls.config.model.objects.filter(id=obj_id).first()
        if not obj:
            raise CxcCatalogoError(
                code=cls.config.code_not_found,
                message="Consecutivo no existe.",
                solution="Verifique el consecutivo indicado.",
                field=cls.config.field,
                status_code=404,
            )
        data = {"id": obj.id, "bodega": obj.bodega_id, "consecutivo": obj.consecutivo}
        obj.delete()
        return {"message": "Consecutivo eliminado exitosamente", "data": data}

    @classmethod
    def get_by_id(cls, user, obj_id: int) -> Dict:
        cls._validate_permissions(user, "view")
        obj = cls.config.model.objects.filter(id=obj_id).first()
        if not obj:
            raise CxcCatalogoError(
                code=cls.config.code_not_found,
                message="Consecutivo no existe.",
                solution="Verifique el consecutivo indicado.",
                field=cls.config.field,
                status_code=404,
            )
        from ewoa.cxc.serializers.catalogos_cxc import (
            ConsecutivoNotaCreditoCxcSerializer,
            ConsecutivoReciboCxcSerializer,
        )

        serializer_cls = (
            ConsecutivoReciboCxcSerializer
            if cls.config.model is ConsecutivoReciboCxc
            else ConsecutivoNotaCreditoCxcSerializer
        )
        return {"message": cls.config.titulo_detalle, "data": serializer_cls(obj).data}

    @classmethod
    def delete_all(cls, request) -> Dict:
        cls._validate_permissions(request.user, "delete")
        eliminados, _ = cls.config.model.objects.all().delete()
        return {
            "message": "Consecutivos eliminadas exitosamente",
            "data": {"eliminados": int(eliminados), "no_eliminados": 0},
        }


class ConsecutivoReciboCxcService(BaseConsecutivoCxcService):
    config = ConsecutivoConfig(
        model=ConsecutivoReciboCxc,
        permiso_prefijo="consecutivorecibocxc",
        titulo_plural="Consecutivos Recibos CxC",
        titulo_detalle="Información Consecutivo Recibos CxC",
        field="consecutivo_recibo",
        code_permiso="CXCCONRC_001",
        code_duplicado="CXCCONRC_002",
        code_not_found="CXCCONRC_003",
        code_validacion="CXCCONRC_006",
    )


class ConsecutivoNotaCreditoCxcService(BaseConsecutivoCxcService):
    config = ConsecutivoConfig(
        model=ConsecutivoNotaCreditoCxc,
        permiso_prefijo="consecutivonotacreditocxc",
        titulo_plural="Consecutivos Notas Crédito CxC",
        titulo_detalle="Información Consecutivo Notas Crédito CxC",
        field="consecutivo_nota_credito",
        code_permiso="CXCCONNC_001",
        code_duplicado="CXCCONNC_002",
        code_not_found="CXCCONNC_003",
        code_validacion="CXCCONNC_006",
    )


class BancoCajaService:
    """
    Servicio de bancos/cajas CxC.
    """

    @staticmethod
    def _validate_permissions(user, action: str) -> None:
        permission = f"cxc.{action}_bancocaja"
        if not user or not user.is_authenticated or not user.has_perm(permission):
            raise CxcCatalogoError(
                code="BAN_001",
                message="No tiene permiso.",
                solution="Solicite permisos al administrador del sistema.",
                field="banco",
                status_code=403,
            )

    @staticmethod
    def _validar_descripcion_requerida(descripcion: Optional[str]) -> str:
        desc = str(descripcion or "").strip()
        if not desc:
            raise CxcCatalogoError(
                code="BAN_004",
                message="La descripción es requerida.",
                solution="Ingrese una descripción para el banco/caja.",
                field="descripcion",
            )
        if len(desc) > 250:
            raise CxcCatalogoError(
                code="BAN_006",
                message="La descripción no es válida.",
                solution="Use una descripción de máximo 250 caracteres.",
                field="descripcion",
            )
        return desc

    @staticmethod
    def _es_error_descripcion_duplicada(exc: Exception) -> bool:
        """
        True si el fallo de validación/integridad es por descripción única.
        """
        claves_unicidad = (
            "unique",
            "ya existe",
            "duplicate",
            "already exists",
            "must be unique",
            "debe ser única",
            "debe ser unico",
            "debe ser único",
        )

        def _menciona_unicidad(texto: str) -> bool:
            t = (texto or "").lower()
            return any(k in t for k in claves_unicidad)

        texto = str(exc).lower()
        if "descripcion" in texto and _menciona_unicidad(texto):
            return True
        detail = getattr(exc, "detail", None)
        if isinstance(detail, dict):
            errores = detail.get("descripcion")
            if errores:
                if not isinstance(errores, (list, tuple)):
                    errores = [errores]
                mensajes = " ".join(str(e) for e in errores)
                return _menciona_unicidad(mensajes)
        return False

    @staticmethod
    def _error_banco_duplicado() -> CxcCatalogoError:
        return CxcCatalogoError(
            code="BAN_002",
            message="Ya existe un banco/caja con esa descripción.",
            solution="Seleccione el banco existente o use una descripción diferente.",
            field="descripcion",
        )

    @staticmethod
    def create(user, serializer):
        BancoCajaService._validate_permissions(user, "add")
        descripcion = BancoCajaService._validar_descripcion_requerida(
            serializer.initial_data.get("descripcion")
        )
        if BancoCaja.objects.filter(descripcion__iexact=descripcion).exists():
            raise BancoCajaService._error_banco_duplicado()
        try:
            serializer.is_valid(raise_exception=True)
        except Exception as exc:  # noqa: BLE001
            if BancoCajaService._es_error_descripcion_duplicada(exc):
                raise BancoCajaService._error_banco_duplicado() from exc
            raise CxcCatalogoError(
                code="BAN_006",
                message="Datos inválidos.",
                solution="Verifique la información del banco/caja.",
                field="banco",
            ) from exc
        try:
            obj = serializer.save(activo=True, descripcion=descripcion)
        except IntegrityError as exc:
            raise BancoCajaService._error_banco_duplicado() from exc
        from ewoa.cxc.serializers.catalogos_cxc import BancoCajaSerializer

        return {
            "message": "Banco registrado exitosamente",
            "data": BancoCajaSerializer(obj).data,
        }

    @staticmethod
    def update(user, serializer):
        BancoCajaService._validate_permissions(user, "change")
        descripcion = BancoCajaService._validar_descripcion_requerida(
            serializer.initial_data.get("descripcion")
        )
        qs_dup = BancoCaja.objects.filter(descripcion__iexact=descripcion)
        if serializer.instance is not None:
            qs_dup = qs_dup.exclude(pk=serializer.instance.pk)
        if qs_dup.exists():
            raise BancoCajaService._error_banco_duplicado()
        try:
            serializer.is_valid(raise_exception=True)
        except Exception as exc:  # noqa: BLE001
            if BancoCajaService._es_error_descripcion_duplicada(exc):
                raise BancoCajaService._error_banco_duplicado() from exc
            raise CxcCatalogoError(
                code="BAN_006",
                message="Datos inválidos.",
                solution="Verifique la información del banco/caja.",
                field="banco",
            ) from exc
        try:
            obj = serializer.save(descripcion=descripcion)
        except IntegrityError as exc:
            raise BancoCajaService._error_banco_duplicado() from exc
        from ewoa.cxc.serializers.catalogos_cxc import BancoCajaSerializer

        return {
            "message": "Banco modificado exitosamente",
            "data": BancoCajaSerializer(obj).data,
        }

    @staticmethod
    def get_by_id(user, banco_id: int):
        BancoCajaService._validate_permissions(user, "view")
        banco = BancoCaja.objects.filter(id=banco_id).first()
        if not banco:
            raise CxcCatalogoError(
                code="BAN_003",
                message="Banco/Caja no existe.",
                solution="Verifique el registro solicitado.",
                field="banco",
                status_code=404,
            )
        from ewoa.cxc.serializers.catalogos_cxc import BancoCajaSerializer

        return {
            "message": "Información Banco/Caja",
            "data": BancoCajaSerializer(banco).data,
        }

    @staticmethod
    def delete(user, banco_id: int):
        BancoCajaService._validate_permissions(user, "delete")
        banco = BancoCaja.objects.filter(id=banco_id).first()
        if not banco:
            raise CxcCatalogoError(
                code="BAN_003",
                message="Banco/Caja no existe.",
                solution="Verifique el registro solicitado.",
                field="banco",
                status_code=404,
            )
        motivo = _motivo_bloqueo_banco(banco)
        if motivo:
            raise CxcCatalogoError(
                code="BAN_005",
                message=f"Banco/Caja no se puede eliminar: {motivo}.",
                solution=(
                    "No elimine bancos con movimientos operativos o contables. "
                    "Si ya no se usa, desactívelo."
                ),
                field="banco",
            )
        try:
            data = {"id": banco.id, "descripcion": banco.descripcion}
            banco.delete()
            return {"message": "Banco eliminado exitosamente", "data": data}
        except (IntegrityError, ProtectedError, RestrictedError) as exc:
            raise CxcCatalogoError(
                code="BAN_005",
                message="Banco/Caja está en uso.",
                solution="No se puede eliminar mientras tenga relaciones activas.",
                field="banco",
            ) from exc

    @staticmethod
    def delete_all(request):
        BancoCajaService._validate_permissions(request.user, "delete")
        eliminados = 0
        no_eliminados = 0
        for banco in BancoCaja.objects.all().iterator():
            if _motivo_bloqueo_banco(banco):
                no_eliminados += 1
                continue
            try:
                banco.delete()
                eliminados += 1
            except (IntegrityError, ProtectedError, RestrictedError):
                no_eliminados += 1
        return {
            "message": "Bancos/Cajas eliminadas exitosamente",
            "data": {
                "eliminados": eliminados,
                "no_eliminados": no_eliminados,
            },
        }


class CuentaBancariaCajaService:
    """
    Servicio de cuentas bancarias/caja CxC.
    """

    @staticmethod
    def _validate_permissions(user, action: str) -> None:
        permission = f"cxc.{action}_cuentabancariacaja"
        if not user or not user.is_authenticated or not user.has_perm(permission):
            raise CxcCatalogoError(
                code="CTABAN_001",
                message="No tiene permiso.",
                solution="Solicite permisos al administrador del sistema.",
                field="cuenta_bancaria",
                status_code=403,
            )

    @staticmethod
    def _validar_banco_caja_activo(banco_caja_id: Optional[int]) -> None:
        banco = BancoCaja.objects.filter(id=banco_caja_id).first()
        if not banco:
            raise CxcCatalogoError(
                code="BAN_003",
                message="Banco/Caja no existe.",
                solution="Seleccione un banco/caja válido.",
                field="banco_caja",
            )
        if not banco.activo:
            raise CxcCatalogoError(
                code="BAN_007",
                message="Banco/Caja inactivo.",
                solution="Seleccione un banco/caja activo.",
                field="banco_caja",
            )

    @staticmethod
    def _validar_numero_cuenta(numero_cuenta: Optional[str]) -> str:
        numero = str(numero_cuenta or "").strip()
        if not numero:
            raise CxcCatalogoError(
                code="CTABAN_004",
                message="El número de cuenta es requerido.",
                solution="Ingrese el número de cuenta bancaria.",
                field="numero_cuenta",
            )
        if len(numero) > 50:
            raise CxcCatalogoError(
                code="CTABAN_006",
                message="El número de cuenta no es válido.",
                solution="Use un número de cuenta de máximo 50 caracteres.",
                field="numero_cuenta",
            )
        return numero

    @staticmethod
    def _assert_cuenta_unica(
        *,
        banco_caja_id: int,
        numero_cuenta: str,
        excluir_id: Optional[int] = None,
    ) -> None:
        qs = CuentaBancariaCaja.objects.filter(
            banco_caja_id=banco_caja_id,
            numero_cuenta=numero_cuenta,
        )
        if excluir_id is not None:
            qs = qs.exclude(pk=excluir_id)
        if qs.exists():
            raise CxcCatalogoError(
                code="CTABAN_002",
                message=(
                    "Ya existe una cuenta bancaria con ese número "
                    "para el banco/caja."
                ),
                solution="Use un número de cuenta diferente o cambie el banco/caja.",
                field="numero_cuenta",
            )

    @staticmethod
    @transaction.atomic
    def create(user, serializer):
        CuentaBancariaCajaService._validate_permissions(user, "add")
        banco_caja_id = serializer.initial_data.get("banco_caja")
        CuentaBancariaCajaService._validar_banco_caja_activo(banco_caja_id)
        numero_cuenta = CuentaBancariaCajaService._validar_numero_cuenta(
            serializer.initial_data.get("numero_cuenta")
        )
        CuentaBancariaCajaService._assert_cuenta_unica(
            banco_caja_id=int(banco_caja_id),
            numero_cuenta=numero_cuenta,
        )
        try:
            serializer.is_valid(raise_exception=True)
        except Exception as exc:  # noqa: BLE001
            raise CxcCatalogoError(
                code="CTABAN_006",
                message="Datos inválidos.",
                solution="Verifique la información de la cuenta bancaria.",
                field="cuenta_bancaria",
            ) from exc
        try:
            obj = serializer.save(activo=True, numero_cuenta=numero_cuenta)
        except IntegrityError as exc:
            raise CxcCatalogoError(
                code="CTABAN_002",
                message=(
                    "Ya existe una cuenta bancaria con ese número "
                    "para el banco/caja."
                ),
                solution="Use un número de cuenta diferente o cambie el banco/caja.",
                field="numero_cuenta",
            ) from exc
        from ewoa.cxc.serializers.catalogos_cxc import CuentaBancariaCajaSerializer

        return {
            "message": "Cuenta Bancaria registrada exitosamente",
            "data": CuentaBancariaCajaSerializer(obj).data,
        }

    @staticmethod
    @transaction.atomic
    def update(user, serializer):
        CuentaBancariaCajaService._validate_permissions(user, "change")
        banco_caja_id = serializer.initial_data.get("banco_caja")
        if banco_caja_id in (None, ""):
            banco_caja_id = serializer.instance.banco_caja_id
        CuentaBancariaCajaService._validar_banco_caja_activo(banco_caja_id)
        # Si no envían numero_cuenta, conservar el actual (pero no permitir vacío).
        if "numero_cuenta" in serializer.initial_data:
            numero_cuenta = CuentaBancariaCajaService._validar_numero_cuenta(
                serializer.initial_data.get("numero_cuenta")
            )
        else:
            numero_cuenta = CuentaBancariaCajaService._validar_numero_cuenta(
                getattr(serializer.instance, "numero_cuenta", None)
            )
        CuentaBancariaCajaService._assert_cuenta_unica(
            banco_caja_id=int(banco_caja_id),
            numero_cuenta=numero_cuenta,
            excluir_id=serializer.instance.pk,
        )
        try:
            serializer.is_valid(raise_exception=True)
        except Exception as exc:  # noqa: BLE001
            raise CxcCatalogoError(
                code="CTABAN_006",
                message="Datos inválidos.",
                solution="Verifique la información de la cuenta bancaria.",
                field="cuenta_bancaria",
            ) from exc
        try:
            obj = serializer.save(numero_cuenta=numero_cuenta)
        except IntegrityError as exc:
            raise CxcCatalogoError(
                code="CTABAN_002",
                message=(
                    "Ya existe una cuenta bancaria con ese número "
                    "para el banco/caja."
                ),
                solution="Use un número de cuenta diferente o cambie el banco/caja.",
                field="numero_cuenta",
            ) from exc
        from ewoa.cxc.serializers.catalogos_cxc import CuentaBancariaCajaSerializer

        return {
            "message": "Cuenta Bancaria modificada exitosamente",
            "data": CuentaBancariaCajaSerializer(obj).data,
        }

    @staticmethod
    def get_by_id(user, cuenta_id: int):
        CuentaBancariaCajaService._validate_permissions(user, "view")
        cuenta = CuentaBancariaCaja.objects.filter(id=cuenta_id).first()
        if not cuenta:
            raise CxcCatalogoError(
                code="CTABAN_003",
                message="Cuenta bancaria no existe.",
                solution="Verifique el registro solicitado.",
                field="cuenta_bancaria",
                status_code=404,
            )
        from ewoa.cxc.serializers.catalogos_cxc import CuentaBancariaCajaSerializer

        return {
            "message": "Información Cuenta Bancaria",
            "data": CuentaBancariaCajaSerializer(cuenta).data,
        }

    @staticmethod
    def delete(user, cuenta_id: int):
        CuentaBancariaCajaService._validate_permissions(user, "delete")
        cuenta = CuentaBancariaCaja.objects.filter(id=cuenta_id).first()
        if not cuenta:
            raise CxcCatalogoError(
                code="CTABAN_003",
                message="Cuenta bancaria no existe.",
                solution="Verifique el registro solicitado.",
                field="cuenta_bancaria",
                status_code=404,
            )
        motivo = _motivo_bloqueo_cuenta_bancaria(cuenta)
        if motivo:
            raise CxcCatalogoError(
                code="CTABAN_005",
                message=f"Cuenta bancaria no se puede eliminar: {motivo}.",
                solution=(
                    "No elimine cuentas con movimientos operativos o contables. "
                    "Si ya no se usa, desactívela."
                ),
                field="cuenta_bancaria",
            )
        try:
            data = {"id": cuenta.id, "numero_cuenta": cuenta.numero_cuenta}
            cuenta.delete()
            return {"message": "Cuenta Bancaria eliminada exitosamente", "data": data}
        except (IntegrityError, ProtectedError, RestrictedError) as exc:
            raise CxcCatalogoError(
                code="CTABAN_005",
                message="Cuenta bancaria está en uso.",
                solution="No se puede eliminar mientras tenga relaciones activas.",
                field="cuenta_bancaria",
            ) from exc

    @staticmethod
    def delete_all(request):
        CuentaBancariaCajaService._validate_permissions(request.user, "delete")
        eliminados = 0
        no_eliminados = 0
        for cuenta in CuentaBancariaCaja.objects.all().iterator():
            if _motivo_bloqueo_cuenta_bancaria(cuenta):
                no_eliminados += 1
                continue
            try:
                cuenta.delete()
                eliminados += 1
            except (IntegrityError, ProtectedError, RestrictedError):
                no_eliminados += 1
        return {
            "message": "Cuentas bancarias eliminadas exitosamente",
            "data": {
                "eliminados": eliminados,
                "no_eliminados": no_eliminados,
            },
        }


class FacturasConSaldoService:
    """
    Consulta de facturas con saldo para CxC.
    """

    @staticmethod
    def _validate_permissions(user) -> None:
        if (
            not user
            or not user.is_authenticated
            or not user.has_perm("inventory.view_documento")
        ):
            raise CxcCatalogoError(
                code="DOCINV_001",
                message="No tiene permiso.",
                solution="Solicite permisos al administrador del sistema.",
                field="facturas_con_saldo",
                status_code=403,
            )

    @staticmethod
    def _parse_tercero_id_query(tercero_id: Any) -> Optional[int]:
        if tercero_id in (None, ""):
            return None
        try:
            return int(tercero_id)
        except (TypeError, ValueError):
            raise CxcCatalogoError(
                code="TER_003",
                message="El parámetro tercero debe ser un número entero válido.",
                solution="Envíe el id del tercero como número.",
                field="tercero",
            )

    @staticmethod
    def _validar_tercero(tercero_id: int) -> Tercero:
        tercero = Tercero.objects.filter(id=tercero_id).first()
        if not tercero:
            raise CxcCatalogoError(
                code="TER_003",
                message="Tercero no existe.",
                solution="Verifique el tercero solicitado.",
                field="tercero",
            )
        if not getattr(tercero, "activo", False):
            raise CxcCatalogoError(
                code="TER_007",
                message="Tercero inactivo.",
                solution="Seleccione un tercero activo.",
                field="tercero",
            )
        return tercero

    @classmethod
    def consultar(cls, user, *, fecha, tercero_id) -> Dict:
        cls._validate_permissions(user)
        if not fecha:
            raise CxcCatalogoError(
                code="DOCINV_006",
                message="La fecha es requerida.",
                solution="Envíe una fecha válida en formato YYYY-MM-DD.",
                field="fecha",
            )
        try:
            fecha_ref: date = safe_parse_date(fecha)
        except ValueError as exc:
            raise CxcCatalogoError(
                code="DOCINV_006",
                message="La fecha no tiene un formato válido.",
                solution="Use formato YYYY-MM-DD.",
                field="fecha",
            ) from exc
        tercero_pk = cls._parse_tercero_id_query(tercero_id)
        if tercero_pk is not None:
            cls._validar_tercero(tercero_pk)

        # Subquery: para cada documento devuelve el pk del SaldoCxc correspondiente al
        # período más reciente que sea menor o igual a fecha_ref (año/mes).
        # Esto permite que si el trigger registró saldo=0 en el período actual, ese
        # registro sea el vigente y la factura quede excluida (saldo ya pagado).
        latest_pk_subq = (
            SaldoCxc.objects.filter(
                documento_id=OuterRef("documento_id"),
            )
            .filter(
                Q(anio__lt=fecha_ref.year)
                | Q(anio=fecha_ref.year, mes__lte=fecha_ref.month)
            )
            .order_by("-anio", "-mes")
            .values("pk")[:1]
        )
        filtros_documento = {
            "documento__fecha__lte": fecha_ref,
            "documento__anulado": False,
        }
        qs: QuerySet = SaldoCxc.objects.select_related(
            "documento__tercero",
            "documento__operador_crediticio",
            "documento__tipo_de_documento",
            "documento__cxc_documento",
        ).filter(**filtros_documento)
        if tercero_pk is not None:
            qs = qs.filter(q_documento_pertenece_tercero_cxc(tercero_pk))
        qs = (
            qs.annotate(latest_pk=Subquery(latest_pk_subq))
            .filter(pk=F("latest_pk"), saldo__gt=0)
            .order_by(
                "documento__fecha", "documento__prefijo", "documento__numero_documento"
            )
        )
        items = list(qs)
        notas_map = notas_hijas_por_origen(
            [item.documento_id for item in items],
            "cxc_documento",
            fecha_hasta=fecha_ref,
        )
        data = []
        for item in items:
            documento_cxc = getattr(item.documento, "cxc_documento", None)
            if not documento_cxc:
                continue
            doc = item.documento
            clase = doc.tipo_de_documento.clase_documento
            if not se_lista_como_fila_cartera(clase, doc.factura_origen_id):
                continue
            hijas = notas_map.get(doc.id, [])
            saldo = item.saldo + ajuste_saldo_notas_hijas(hijas, "cxc_documento")
            if saldo <= 0:
                continue
            venc = documento_cxc.fecha_vencimiento
            dias_vencidos = 0
            vence_en_dias = 0
            if venc < fecha_ref:
                dias_vencidos = (fecha_ref - venc).days
            else:
                vence_en_dias = (venc - fecha_ref).days
            tercero = tercero_cxc_desde_documento(doc)
            documento_externo = (doc.documento_externo or "").strip() or None
            data.append(
                {
                    "id": documento_cxc.id,
                    "documento_id": doc.id,
                    "prefijo": doc.prefijo,
                    "numero_documento": doc.numero_documento,
                    "documento_externo": documento_externo,
                    "referencia_importacion": extraer_referencia_importacion(
                        documento_externo
                    ),
                    "fecha": doc.fecha,
                    "fecha_vencimiento": venc,
                    "dias_vencidos": dias_vencidos,
                    "vence_en_dias": vence_en_dias,
                    "tercero": tercero.id if tercero else None,
                    "tercero_desc": tercero.descripcion if tercero else "",
                    "valor_total": documento_cxc.valor_factura
                    or documento_cxc.valor_notas_debito,
                    "saldo": saldo,
                    "notas": payload_notas(hijas, "cxc_documento"),
                    "created_at": documento_cxc.created_at,
                    "updated_at": documento_cxc.updated_at,
                }
            )
        return {"message": "Facturas con saldo", "data": data}


class SaldoAnticipoTerceroService:
    """
    Consulta de saldo de anticipo por tercero y periodo.
    """

    @staticmethod
    def _validate_permissions(user) -> None:
        if (
            not user
            or not user.is_authenticated
            or not user.has_perm("cxc.view_recibocaja")
        ):
            raise CxcCatalogoError(
                code="CXCREC_001",
                message="No tiene permiso.",
                solution="Solicite permisos al administrador del sistema.",
                field="saldo_anticipo_tercero",
                status_code=403,
            )

    @staticmethod
    def _validar_fecha_y_periodo(fecha) -> date:
        if not fecha:
            raise CxcCatalogoError(
                code="PER_003",
                message="La fecha es requerida.",
                solution="Envíe una fecha válida en formato YYYY-MM-DD.",
                field="fecha",
            )
        try:
            fecha_ref: date = safe_parse_date(fecha)
        except ValueError as exc:
            raise CxcCatalogoError(
                code="PER_003",
                message="La fecha no tiene un formato válido.",
                solution="Use formato YYYY-MM-DD.",
                field="fecha",
            ) from exc
        existe_periodo = Periodo.objects.filter(
            anio=fecha_ref.year,
            mes=fecha_ref.month,
        ).exists()
        if not existe_periodo:
            raise CxcCatalogoError(
                code="PER_003",
                message="Periodo no existe.",
                solution="Cree el periodo para la fecha indicada.",
                field="fecha",
            )
        return fecha_ref

    @staticmethod
    def _parse_tercero_id_query(tercero_id: Any) -> Optional[int]:
        if tercero_id in (None, ""):
            return None
        try:
            return int(tercero_id)
        except (TypeError, ValueError):
            raise CxcCatalogoError(
                code="TER_003",
                message="El parámetro tercero debe ser un número entero válido.",
                solution="Envíe el id del tercero como número.",
                field="tercero",
            )

    @staticmethod
    def _validar_tercero(tercero_id: Optional[int]) -> Tercero:
        if not tercero_id:
            raise CxcCatalogoError(
                code="TER_003",
                message="El tercero es requerido.",
                solution="Seleccione un tercero válido.",
                field="tercero",
            )
        tercero = Tercero.objects.filter(id=tercero_id).first()
        if not tercero:
            raise CxcCatalogoError(
                code="TER_003",
                message="Tercero no existe.",
                solution="Verifique el tercero solicitado.",
                field="tercero",
            )
        if not getattr(tercero, "activo", False):
            raise CxcCatalogoError(
                code="TER_007",
                message="Tercero inactivo.",
                solution="Seleccione un tercero activo.",
                field="tercero",
            )
        return tercero

    @classmethod
    def consultar(cls, user, *, fecha, tercero_id) -> Dict:
        cls._validate_permissions(user)
        fecha_ref = cls._validar_fecha_y_periodo(fecha)
        tercero = cls._validar_tercero(cls._parse_tercero_id_query(tercero_id))
        saldo = (
            SaldoAnticipoTercero.objects.filter(
                anio=fecha_ref.year,
                mes=fecha_ref.month,
                tercero_id=tercero.id,
            )
            .values_list("saldo", flat=True)
            .first()
        )
        return {
            "message": "Saldo de anticipo consultado exitosamente",
            "data": {
                "anio": fecha_ref.year,
                "mes": fecha_ref.month,
                "tercero": tercero.id,
                "tercero_desc": tercero.descripcion,
                "saldo": saldo if saldo is not None else Decimal("0"),
            },
        }
