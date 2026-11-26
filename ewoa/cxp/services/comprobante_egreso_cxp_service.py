"""
Creación y consulta de comprobante de egreso / nota crédito CxP.
"""

from __future__ import annotations

import logging
from decimal import Decimal, InvalidOperation
from io import BytesIO
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Tuple

from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.db.models import Prefetch, Q
from django.http import FileResponse
from django.template.loader import render_to_string
from django.utils import timezone
from weasyprint import HTML

from ewoa.common.models.periodo import EstadoPeriodoChoices, Periodo
from ewoa.common.models.tercero import Tercero
from ewoa.common.services.consecutivo_hueco_service import (
    consecutivo_tras_eliminar_ultimo,
    max_numero_serie,
    siguiente_consecutivo_max_mas_uno,
)
from ewoa.common.utils.enviar_correo import EnvioCorreo
from ewoa.contabilidad.constants.eventos_contabilidad import ORIGEN_CXP
from ewoa.contabilidad.services.reversion_interfaz_contabilidad_service import (
    ReversionInterfazContabilidadService,
)
from ewoa.core.tenant_transaction import resolve_tenant_db_alias
from ewoa.cxc.models import CuentaBancariaCaja
from ewoa.cxc.services.configuracion_cxc_service import ConfiguracionCxcService
from ewoa.cxp.errors.errores_cxp import CxpError
from ewoa.cxp.models import (
    ConsecutivoEgresoCxp,
    ConsecutivoNotaCreditoCxp,
    DocumentoCxp,
    EgresoCuentaBancaria,
    EgresoObligacionPagada,
    EgresoPago,
    SaldoAnticipoTerceroCxp,
    SaldoCxp,
    TipoDocumentoEgresoChoices,
)
from ewoa.cxp.services.egreso_interfaz_contabilidad_service import (
    EgresoInterfazContabilidadService,
)
from ewoa.cxp.utils.interfaz_contabilidad import (
    egreso_cxp_incluye_saldo_inicial,
    egreso_cxp_sincronizar_estado_interfaz_si_desfasado,
    egreso_cxp_tiene_detalle_contabilizable,
)
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.forma_pago import FormaDePago
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)
from ewoa.utils.date_utils import safe_parse_date
from ewoa.utils.formatters import formato_colombiano

logger = logging.getLogger(__name__)

D = Decimal

_FIELD_LABELS = {
    "valor_anticipo_aplicado": "anticipo aplicado",
    "valor_pagado": "valor pagado",
    "valor_cuenta_bancaria": "valor por forma de pago / tesorería",
    "obligaciones_pagadas": "obligaciones pagadas",
}


def _d(x: Any) -> Decimal:
    if x is None:
        return D("0")
    if isinstance(x, Decimal):
        return x
    return D(str(x))


def _q6(x: Decimal) -> Decimal:
    return x.quantize(D("0.000001"))


def _max_ajuste_al_peso() -> Decimal:
    return ConfiguracionCxcService.get_ajuste_al_peso()


def _ajuste_micro_linea_por_faltante(
    saldo_obligacion: Decimal, valor_pagado_declarado: Decimal
) -> Decimal:
    """
    Diferencia saldo vs abono absorbible hasta el tope de configuración (como CxC).
    """
    faltante = max(D("0"), saldo_obligacion - valor_pagado_declarado)
    tope = _max_ajuste_al_peso()
    if D("0") < faltante <= tope:
        return faltante
    return D("0")


def _valor_pagado_para_trigger_saldo(
    saldo_obligacion: Decimal,
    valor_pagado_declarado: Decimal,
    ajuste_faltante: Decimal,
) -> Decimal:
    return _q6(min(saldo_obligacion, valor_pagado_declarado + ajuste_faltante))


def _ajuste_y_valor_saldo_linea_pago(
    saldo_obligacion: Decimal,
    valor_pagado_declarado: Decimal,
    tipo_egreso: int,
) -> tuple[Decimal, Decimal]:
    if tipo_egreso != TipoDocumentoEgresoChoices.PAGO_EGRESO:
        return D("0"), _q6(valor_pagado_declarado)
    ajuste = _ajuste_micro_linea_por_faltante(saldo_obligacion, valor_pagado_declarado)
    vp_saldo = _valor_pagado_para_trigger_saldo(
        saldo_obligacion, valor_pagado_declarado, ajuste
    )
    return ajuste, vp_saldo


def _ajuste_valor_notas_credito_documento(
    documento_id: int, monto: Decimal, *, revertir: bool
) -> None:
    """
    Acumula o revierte `valor_notas_credito` en CxP; el saldo lo mantienen los triggers
    SQL.
    """
    row = (
        DocumentoCxp.objects.select_for_update()
        .filter(documento_id=documento_id)
        .first()
    )
    if not row:
        return
    actual = _d(row.valor_notas_credito)
    if revertir:
        row.valor_notas_credito = _q6(max(D("0"), actual - monto))
    else:
        row.valor_notas_credito = _q6(actual + monto)
    row.save(update_fields=["valor_notas_credito", "updated_at"])


def _usuario_sin_prefijo_empresa(user: Any) -> str:
    raw = (getattr(user, "get_username", lambda: "")() or "").strip()
    if "_" in raw:
        prefijo, resto = raw.split("_", 1)
        if prefijo.isdigit():
            return resto
    return raw


def _parse_decimal_payload(value: Any, *, field: str) -> Decimal:
    field_label = _FIELD_LABELS.get(field, field.replace("_", " "))
    if value in (None, ""):
        return D("0")
    try:
        return _q6(D(str(value)))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise CxpError(
            code="CXPEGR_006",
            message=f"El valor de {field_label} no es numérico.",
            solution=f"Ingresa un valor numérico válido para {field_label}.",
            field=field,
        ) from exc


def _parse_lineas_tesoreria_egreso(
    cuentas_in: List[Dict[str, Any]],
) -> Tuple[List[Tuple[Optional[int], Optional[int], Decimal]], Decimal]:
    """Parsea valor_cuenta_bancaria del egreso.

    Retorna (filas, total) donde cada fila es (forma_pago_id | None,
    cuenta_bancaria_caja_id | None, valor_pagado).
    """
    total_cuentas = D("0")
    cuentas_rows: List[Tuple[Optional[int], Optional[int], Decimal]] = []
    formas_vistas: set[int] = set()
    cuentas_vistas: set[int] = set()

    for item in cuentas_in:
        if not isinstance(item, dict):
            raise CxpError(
                code="CXPEGR_006",
                message="Cada línea de pago debe ser un objeto válido.",
                solution="Revise la estructura de valor_cuenta_bancaria.",
                field="valor_cuenta_bancaria",
            )
        forma_raw = item.get("forma_pago")
        cuenta_raw = item.get("cuenta_bancaria_caja")
        forma_pago_id: Optional[int] = None
        cuenta_pk: Optional[int] = None

        if forma_raw not in (None, ""):
            try:
                forma_pago_id = int(forma_raw)
            except (TypeError, ValueError) as exc:
                raise CxpError(
                    code="CXPEGR_006",
                    message="La forma de pago seleccionada no es válida.",
                    solution="Selecciona una forma de pago válida en la línea.",
                    field="forma_pago",
                ) from exc
            forma = FormaDePago.objects.filter(id=forma_pago_id).first()
            if not forma:
                raise CxpError(
                    code="CXPEGR_006",
                    message="La forma de pago no existe.",
                    solution="Selecciona una forma de pago activa.",
                    field="forma_pago",
                )
            if not forma.activo:
                raise CxpError(
                    code="CXPEGR_006",
                    message="La forma de pago está inactiva.",
                    solution="Usa formas de pago activas.",
                    field="forma_pago",
                )
            if forma_pago_id in formas_vistas:
                raise CxpError(
                    code="CXPEGR_006",
                    message="No se permite repetir la misma forma de pago en el comprobante.",
                    solution="Consolida el valor en una sola línea por forma de pago.",
                    field="forma_pago",
                )
            formas_vistas.add(forma_pago_id)

        if cuenta_raw not in (None, ""):
            try:
                cuenta_pk = int(cuenta_raw)
            except (TypeError, ValueError) as exc:
                raise CxpError(
                    code="CXPEGR_006",
                    message="La cuenta bancaria/caja seleccionada no es válida.",
                    solution="Selecciona una cuenta bancaria/caja válida en la línea.",
                    field="valor_cuenta_bancaria",
                ) from exc
            if cuenta_pk in cuentas_vistas:
                raise CxpError(
                    code="CXPEGR_006",
                    message="No se permite repetir la misma cuenta bancaria/caja en el comprobante.",
                    solution="Consolida el valor en una sola línea por cuenta bancaria/caja.",
                    field="valor_cuenta_bancaria",
                )
            c = CuentaBancariaCaja.objects.filter(id=cuenta_pk).first()
            if not c:
                raise CxpError(
                    code="CTABAN_003",
                    message="La cuenta bancaria o caja seleccionada no existe.",
                    solution="Selecciona una cuenta válida e intenta nuevamente.",
                    field="valor_cuenta_bancaria",
                )
            if not getattr(c, "activo", True):
                raise CxpError(
                    code="CTABAN_007",
                    message="La cuenta bancaria o caja seleccionada está inactiva.",
                    solution="Selecciona una cuenta activa para registrar el pago.",
                    field="valor_cuenta_bancaria",
                )
            cuentas_vistas.add(cuenta_pk)

        if forma_pago_id is None and cuenta_pk is None:
            raise CxpError(
                code="CXPEGR_006",
                message="Cada línea de pago debe tener una forma de pago seleccionada.",
                solution="Selecciona la forma de pago en cada línea del pago.",
                field="forma_pago",
            )

        vp = _parse_decimal_payload(
            item.get("valor_pagado"), field="valor_cuenta_bancaria"
        )
        if vp <= 0:
            raise CxpError(
                code="CXPEGR_006",
                message="El valor pagado por cuenta debe ser mayor que cero.",
                solution="Registra un valor mayor que cero en cada línea.",
                field="valor_cuenta_bancaria",
            )
        cuentas_rows.append((forma_pago_id, cuenta_pk, vp))
        total_cuentas += vp

    return cuentas_rows, total_cuentas


class ComprobanteEgresoCxpService:
    """
    Reglas de negocio comprobante de egreso y nota crédito CxP.
    """

    PERM_ADD = "cxp.add_egresopago"
    PERM_VIEW = "cxp.view_egresopago"
    PERM_CANCEL = "cxp.change_egresopago"
    PERM_DELETE = "cxp.delete_egresopago"

    @staticmethod
    def _resolver_contexto_impresion(request=None, user=None):
        if request is not None and hasattr(request, "user"):
            return request
        return SimpleNamespace(user=user)

    TIPO_REQ_PAGO = ("comprobante-egreso", "pago", "egreso")
    TIPO_REQ_NOTA = ("nota_credito", "nota-credito", "nota crédito")

    @staticmethod
    def _perm(user, codename: str) -> None:
        if not user or not user.is_authenticated or not user.has_perm(codename):
            raise CxpError(
                code="CXPEGR_001",
                message="No tienes permiso para realizar esta acción en comprobantes de egreso.",
                solution="Solicita acceso al administrador para continuar.",
                field="comprobante_egreso",
                status_code=403,
            )

    @staticmethod
    def _validar_periodo(fecha) -> None:
        p = (
            Periodo.objects.filter(anio=fecha.year, mes=fecha.month)
            .only("id", "estado")
            .first()
        )
        if not p:
            raise CxpError(
                code="PER_003",
                message="No encontramos un período creado para la fecha seleccionada.",
                solution="Selecciona otra fecha o pide crear el período correspondiente.",
                field="fecha",
            )
        if p.estado == EstadoPeriodoChoices.CERRADO:
            raise CxpError(
                code="PER_007",
                message="La fecha seleccionada pertenece a un período cerrado.",
                solution="Usa una fecha de un período abierto o solicita abrir el período.",
                field="fecha",
            )

    @staticmethod
    def _periodos_abiertos_desde(anio: int, mes: int):
        return Periodo.objects.filter(
            Q(anio__gt=anio) | Q(anio=anio, mes__gte=mes),
            estado=EstadoPeriodoChoices.ABIERTO,
        ).order_by("anio", "mes")

    @classmethod
    def _sync_saldos_cxp_periodos_abiertos(
        cls,
        *,
        documento_id: int,
        saldo: Decimal,
        anio_desde: int,
        mes_desde: int,
    ) -> None:
        saldo_q = _q6(saldo)
        for periodo in cls._periodos_abiertos_desde(anio_desde, mes_desde):
            sc, _ = SaldoCxp.objects.select_for_update().get_or_create(
                anio=periodo.anio,
                mes=periodo.mes,
                documento_id=documento_id,
                defaults={"saldo": saldo_q},
            )
            sc.saldo = saldo_q
            sc.save(update_fields=["saldo", "updated_at"])

    @staticmethod
    def _neto_linea(vp: Decimal, vd: Decimal, rf: Decimal, ri: Decimal) -> Decimal:
        return _q6(vp - vd - rf - ri)

    @classmethod
    def _modelo_consecutivo(cls, tipo: int):
        if tipo == TipoDocumentoEgresoChoices.PAGO_EGRESO:
            return ConsecutivoEgresoCxp
        return ConsecutivoNotaCreditoCxp

    @classmethod
    def _siguiente_numero(
        cls, bodega_id: int, tipo: int, numero_solicitado: int | None = None
    ) -> int:
        model = cls._modelo_consecutivo(tipo)
        obj, _ = model.objects.select_for_update().get_or_create(
            bodega_id=bodega_id, defaults={"consecutivo": 0}
        )
        if numero_solicitado is not None:
            n = int(numero_solicitado)
            if n < 1:
                raise CxpError(
                    code="CXPEGR_006",
                    message="El número de documento debe ser un entero mayor o igual a 1.",
                    solution="Indique un número válido o deje el sugerido.",
                    field="numero",
                )
            if EgresoPago.objects.filter(
                bodega_id=bodega_id,
                tipo_documento_egreso=tipo,
                numero_egreso=n,
            ).exists():
                raise CxpError(
                    code="CXPEGR_006",
                    message=(
                        f"Ya existe un comprobante con el consecutivo {n} "
                        "para esta bodega y tipo."
                    ),
                    solution="Use otro número o deje el sugerido por el sistema.",
                    field="numero",
                )
            if n > int(obj.consecutivo):
                obj.consecutivo = n
                obj.save(update_fields=["consecutivo", "updated_at"])
            return n

        qs = EgresoPago.objects.filter(
            bodega_id=bodega_id,
            tipo_documento_egreso=tipo,
        )
        max_usado = max_numero_serie(qs, "numero_egreso")
        n = siguiente_consecutivo_max_mas_uno(max_usado, int(obj.consecutivo))
        if n > int(obj.consecutivo):
            obj.consecutivo = n
            obj.save(update_fields=["consecutivo", "updated_at"])
        return n

    @classmethod
    def _decrementar_consecutivo_si_es_ultimo(
        cls, bodega_id: int, tipo: int, numero_egreso: int
    ) -> None:
        model = cls._modelo_consecutivo(tipo)
        fila = model.objects.select_for_update().filter(bodega_id=bodega_id).first()
        if not fila:
            return
        nuevo = consecutivo_tras_eliminar_ultimo(
            int(fila.consecutivo), int(numero_egreso)
        )
        if nuevo is not None:
            fila.consecutivo = nuevo
            fila.save(update_fields=["consecutivo", "updated_at"])

    @staticmethod
    def _numero_solicitado_desde_payload(payload: Dict[str, Any]) -> int | None:
        raw = payload.get("numero", payload.get("numero_egreso"))
        if raw in (None, ""):
            return None
        try:
            return int(raw)
        except (TypeError, ValueError) as exc:
            raise CxpError(
                code="CXPEGR_006",
                message="El número de documento no es válido.",
                solution="Envía un entero positivo o omite el campo.",
                field="numero",
            ) from exc

    @classmethod
    def obtener_numero_sugerido(
        cls, user, *, tipo_documento: str, bodega_id: int
    ) -> int:
        """
        Peek del siguiente número (no incrementa; informativo para el alta).
        """
        cls._perm(user, cls.PERM_ADD)
        tipo = cls._parse_tipo(str(tipo_documento or ""))
        if bodega_id in (None, ""):
            raise CxpError(
                code="CXPEGR_006",
                message="Debes indicar la bodega del comprobante.",
                solution="Envía bodega con un id válido.",
                field="bodega",
            )
        qs = EgresoPago.objects.filter(
            bodega_id=int(bodega_id),
            tipo_documento_egreso=tipo,
        )
        max_usado = max_numero_serie(qs, "numero_egreso")
        model = cls._modelo_consecutivo(tipo)
        fila = (
            model.objects.filter(bodega_id=int(bodega_id)).only("consecutivo").first()
        )
        almacenado = int(fila.consecutivo) if fila is not None else 0
        return siguiente_consecutivo_max_mas_uno(max_usado, almacenado)

    @classmethod
    def _parse_tipo(cls, raw: str) -> int:
        t = (raw or "").strip().lower()
        if t in cls.TIPO_REQ_PAGO:
            return TipoDocumentoEgresoChoices.PAGO_EGRESO
        if t in cls.TIPO_REQ_NOTA:
            return TipoDocumentoEgresoChoices.NOTA_CREDITO
        raise CxpError(
            code="CXPEGR_006",
            message="El tipo de comprobante enviado no es válido.",
            solution="Selecciona 'comprobante-egreso' o 'nota crédito'.",
            field="tipo_documento",
        )

    @classmethod
    def crear(cls, user, payload: Dict[str, Any]) -> Dict[str, Any]:
        cls._perm(user, cls.PERM_ADD)
        body = payload if isinstance(payload, dict) else dict(payload)

        tipo = cls._parse_tipo(str(body.get("tipo_documento") or ""))
        if body.get("fecha") in (None, ""):
            raise CxpError(
                code="CXPEGR_006",
                message="Debes ingresar una fecha para el comprobante.",
                solution="Ingresa la fecha en formato YYYY-MM-DD.",
                field="fecha",
            )
        try:
            fecha = safe_parse_date(body.get("fecha"))
        except (ValueError, TypeError) as exc:
            raise CxpError(
                code="CXPEGR_006",
                message="La fecha ingresada no tiene un formato válido.",
                solution="Ingresa la fecha en formato YYYY-MM-DD.",
                field="fecha",
            ) from exc

        cls._validar_periodo(fecha)

        bodega_id = body.get("bodega")
        if bodega_id in (None, ""):
            raise CxpError(
                code="CXPEGR_006",
                message="Debes seleccionar una bodega.",
                solution="Selecciona la bodega antes de guardar el comprobante.",
                field="bodega",
            )
        try:
            bodega_pk = int(bodega_id)
        except (TypeError, ValueError) as exc:
            raise CxpError(
                code="CXPEGR_006",
                message="La bodega seleccionada no es válida.",
                solution="Selecciona una bodega válida para continuar.",
                field="bodega",
            ) from exc
        bodega = Bodega.objects.filter(id=bodega_pk).first()
        if not bodega:
            raise CxpError(
                code="CXPEGR_006",
                message="La bodega seleccionada no existe o no está disponible.",
                solution="Actualiza la pantalla y selecciona una bodega válida.",
                field="bodega",
            )
        if not getattr(bodega, "activo", False):
            raise CxpError(
                code="BOD_007",
                message="La bodega seleccionada está inactiva.",
                solution="Selecciona una bodega activa para continuar.",
                field="bodega",
            )

        tercero_id = body.get("tercero")
        if tercero_id in (None, ""):
            raise CxpError(
                code="CXPEGR_006",
                message="Debes seleccionar un proveedor.",
                solution="Selecciona el proveedor para continuar.",
                field="tercero",
            )
        try:
            tercero_pk = int(tercero_id)
        except (TypeError, ValueError) as exc:
            raise CxpError(
                code="CXPEGR_006",
                message="El proveedor seleccionado no es válido.",
                solution="Selecciona un proveedor válido para continuar.",
                field="tercero",
            ) from exc
        tercero = Tercero.objects.filter(id=tercero_pk).first()
        if not tercero:
            raise CxpError(
                code="TER_003",
                message="El proveedor seleccionado no existe.",
                solution="Actualiza la información y selecciona un proveedor válido.",
                field="tercero",
            )
        if not getattr(tercero, "activo", False):
            raise CxpError(
                code="TER_007",
                message="El proveedor seleccionado está inactivo.",
                solution="Selecciona un proveedor activo o solicita su activación.",
                field="tercero",
            )

        descripcion = (body.get("descripcion") or "").strip()

        cuentas_in: List[Dict[str, Any]] = list(body.get("valor_cuenta_bancaria") or [])
        obligs_in: List[Dict[str, Any]] = list(body.get("obligaciones_pagadas") or [])

        valor_anticipo_aplicado = _parse_decimal_payload(
            body.get("valor_anticipo_aplicado"), field="valor_anticipo_aplicado"
        )
        if valor_anticipo_aplicado < 0:
            raise CxpError(
                code="CXPEGR_006",
                message="El valor de anticipo aplicado no puede ser negativo.",
                solution="Ingresa un valor mayor o igual a cero para el anticipo aplicado.",
                field="valor_anticipo_aplicado",
            )
        if (
            tipo == TipoDocumentoEgresoChoices.NOTA_CREDITO
            and valor_anticipo_aplicado > 0
        ):
            raise CxpError(
                code="CXPEGR_006",
                message="En nota crédito no se permite aplicar anticipo.",
                solution="Deja el anticipo aplicado en cero o registra un comprobante de egreso.",
                field="valor_anticipo_aplicado",
            )
        excedente_es_anticipo = bool(body.get("excedente_es_anticipo", False))

        header_valor = body.get("valor_pagado")
        if header_valor not in (None, ""):
            header_valor = _parse_decimal_payload(header_valor, field="valor_pagado")
            if header_valor < 0:
                raise CxpError(
                    code="CXPEGR_006",
                    message="El valor pagado no puede ser negativo.",
                    solution="Ingresa un valor mayor o igual a cero para el valor pagado.",
                    field="valor_pagado",
                )

        with transaction.atomic(using=resolve_tenant_db_alias(user)):
            # —— Formas de pago / tesorería (solo comprobante) ——
            total_cuentas = D("0")
            cuentas_rows: List[Tuple[Optional[int], Optional[int], Decimal]] = []
            if tipo == TipoDocumentoEgresoChoices.PAGO_EGRESO:
                if not cuentas_in and valor_anticipo_aplicado <= 0:
                    raise CxpError(
                        code="CXPEGR_006",
                        message="Debes registrar al menos una forma de pago con valor, o aplicar anticipo disponible.",
                        solution="Agrega una forma de pago con su valor pagado, o aplica el anticipo disponible del proveedor.",
                        field="valor_cuenta_bancaria",
                    )
                if cuentas_in:
                    cuentas_rows, total_cuentas = _parse_lineas_tesoreria_egreso(
                        cuentas_in
                    )
                if cuentas_in and total_cuentas <= 0:
                    raise CxpError(
                        code="CXPEGR_006",
                        message="El valor pagado del comprobante debe ser mayor que cero.",
                        field="valor_cuenta_bancaria",
                    )
                if (
                    cuentas_in
                    and header_valor is not None
                    and _q6(header_valor) != _q6(total_cuentas)
                ):
                    raise CxpError(
                        code="CXPEGR_006",
                        message="El valor pagado no coincide con la suma de las cuentas registradas.",
                        solution="Revisa los valores por forma de pago y asegúrate de que la suma sea igual al valor pagado.",
                        field="valor_pagado",
                    )
            else:
                if cuentas_in:
                    raise CxpError(
                        code="CXPEGR_006",
                        message="En una nota crédito no debes registrar formas de pago / cuentas bancarias.",
                        solution="Elimina el detalle de tesorería y deja solo las obligaciones de la nota crédito.",
                        field="valor_cuenta_bancaria",
                    )
                if header_valor not in (None, "") and _q6(_d(header_valor)) != 0:
                    raise CxpError(
                        code="CXPEGR_006",
                        message="En una nota crédito no debes registrar valor pagado en la cabecera.",
                        solution="Deja el valor pagado en cero o vacío para notas crédito.",
                        field="valor_pagado",
                    )
                total_cuentas = D("0")

            # —— Anticipo sin obligaciones ——
            if not obligs_in:
                if valor_anticipo_aplicado > 0:
                    raise CxpError(
                        code="CXPEGR_006",
                        message="No puede aplicar anticipo sin obligaciones pagadas.",
                        solution="Registra obligaciones pagadas o deja el anticipo aplicado en 0.",
                        field="valor_anticipo_aplicado",
                    )
                if tipo == TipoDocumentoEgresoChoices.NOTA_CREDITO:
                    raise CxpError(
                        code="CXPEGR_006",
                        message="La nota crédito requiere obligaciones pagadas.",
                        solution="Agrega al menos una obligación para poder crear la nota crédito.",
                        field="obligaciones_pagadas",
                    )
                if (
                    tipo == TipoDocumentoEgresoChoices.PAGO_EGRESO
                    and total_cuentas <= 0
                ):
                    raise CxpError(
                        code="CXPEGR_006",
                        message="El valor pagado del comprobante debe ser mayor que cero.",
                        solution="Registra al menos una cuenta con valor pagado mayor que cero.",
                        field="valor_cuenta_bancaria",
                    )

            # —— Obligaciones ——
            lineas: List[Dict[str, Any]] = []
            suma_neto = D("0")
            obligaciones_vistas: set[int] = set()

            for raw in obligs_in:
                oid = raw.get("obligacion")
                if oid in (None, ""):
                    raise CxpError(
                        code="CXPEGR_006",
                        message="Cada obligación pagada debe estar seleccionada.",
                        solution="Selecciona la obligación en cada línea de obligaciones pagadas.",
                        field="obligaciones_pagadas",
                    )
                try:
                    obligacion_pk = int(oid)
                except (TypeError, ValueError) as exc:
                    raise CxpError(
                        code="CXPEGR_006",
                        message="La obligación seleccionada no es válida.",
                        solution="Selecciona una obligación válida en la línea.",
                        field="obligaciones_pagadas",
                    ) from exc
                if obligacion_pk in obligaciones_vistas:
                    raise CxpError(
                        code="CXPEGR_006",
                        message="No se permite repetir la misma obligación en un comprobante.",
                        solution="Consolida el pago en una sola línea por obligación.",
                        field="obligaciones_pagadas",
                    )
                doc_cxp = (
                    DocumentoCxp.objects.select_for_update()
                    .select_related("documento")
                    .filter(id=obligacion_pk)
                    .first()
                )
                if not doc_cxp:
                    raise CxpError(
                        code="CXPEGR_006",
                        message="Una de las obligaciones seleccionadas no existe.",
                        solution="Actualiza la pantalla y vuelve a seleccionar las obligaciones.",
                        field="obligaciones_pagadas",
                    )
                doc = doc_cxp.documento
                if doc.tercero_id != tercero.id:
                    raise CxpError(
                        code="CXPEGR_006",
                        message="Hay obligaciones que no pertenecen al proveedor seleccionado.",
                        solution="Verifica el proveedor y selecciona obligaciones de ese mismo proveedor.",
                        field="obligaciones_pagadas",
                    )
                if getattr(doc, "anulado", False):
                    raise CxpError(
                        code="CXPEGR_006",
                        message="No se puede pagar una obligación cuyo documento está anulado.",
                        solution="Retira esa obligación de la lista y selecciona una obligación vigente.",
                        field="obligaciones_pagadas",
                    )
                saldo_ob = _q6(doc_cxp.saldo)
                if saldo_ob <= 0:
                    raise CxpError(
                        code="CXPEGR_006",
                        message="La obligación no tiene saldo.",
                        solution="Seleccione una obligación con saldo pendiente.",
                        field="obligaciones_pagadas",
                    )
                vp = _parse_decimal_payload(
                    raw.get("valor_pagado"), field="obligaciones_pagadas"
                )
                if vp <= 0:
                    raise CxpError(
                        code="CXPEGR_006",
                        message="El valor abonado de la obligación debe ser mayor que cero.",
                        solution="Ingresa un valor de abono mayor que cero para la obligación.",
                        field="obligaciones_pagadas",
                    )
                if vp > saldo_ob:
                    raise CxpError(
                        code="CXPEGR_006",
                        message=(
                            "El valor pagado "
                            f"{formato_colombiano(vp, 0)} supera el saldo de la obligación "
                            f"{formato_colombiano(saldo_ob, 0)}."
                        ),
                        solution="Disminuye el valor pagado para que no exceda el saldo pendiente.",
                        field="obligaciones_pagadas",
                    )
                vd = _parse_decimal_payload(
                    raw.get("valor_descuento"), field="obligaciones_pagadas"
                )
                rf = _parse_decimal_payload(
                    raw.get("valor_retefuente"), field="obligaciones_pagadas"
                )
                ri = _parse_decimal_payload(
                    raw.get("valor_reteica"), field="obligaciones_pagadas"
                )
                for label, val in (
                    ("descuento", vd),
                    ("retefuente", rf),
                    ("reteica", ri),
                ):
                    if val < 0:
                        raise CxpError(
                            code="CXPEGR_006",
                            message=f"El {label} no puede ser negativo.",
                            solution="Ingresa valores mayores o iguales a cero en descuentos y retenciones.",
                            field="obligaciones_pagadas",
                        )
                    if val > saldo_ob:
                        raise CxpError(
                            code="CXPEGR_006",
                            message=f"El {label} no puede ser mayor que el saldo de la obligación.",
                            solution="Ajusta retenciones o descuentos para no superar el saldo.",
                            field="obligaciones_pagadas",
                        )
                if vd + rf + ri > vp:
                    raise CxpError(
                        code="CXPEGR_006",
                        message="La suma de descuentos y retenciones no puede ser mayor al valor abonado.",
                        solution="Reduce descuentos/retenciones o aumenta el valor abonado de la obligación.",
                        field="obligaciones_pagadas",
                    )
                net = cls._neto_linea(vp, vd, rf, ri)
                if net < 0:
                    raise CxpError(
                        code="CXPEGR_006",
                        message="El neto de la línea no puede ser negativo.",
                        solution="Revisa los valores de abono, descuentos y retenciones en la obligación.",
                        field="obligaciones_pagadas",
                    )
                ajuste_linea, vp_saldo = _ajuste_y_valor_saldo_linea_pago(
                    saldo_ob, vp, tipo
                )
                lineas.append(
                    {
                        "doc_cxp": doc_cxp,
                        "vp": vp,
                        "vp_saldo": vp_saldo,
                        "ajuste": ajuste_linea,
                        "vd": vd,
                        "rf": rf,
                        "ri": ri,
                        "net": net,
                    }
                )
                obligaciones_vistas.add(obligacion_pk)
                suma_neto += net

            # —— Anticipo disponible ——
            ant_row = (
                SaldoAnticipoTerceroCxp.objects.select_for_update()
                .filter(
                    anio=fecha.year,
                    mes=fecha.month,
                    tercero_id=tercero.id,
                )
                .first()
            )
            saldo_anticipo_antes = _q6(ant_row.saldo) if ant_row else D("0")
            if valor_anticipo_aplicado > saldo_anticipo_antes:
                raise CxpError(
                    code="CXPEGR_006",
                    message=(
                        "El anticipo aplicado "
                        f"({formato_colombiano(valor_anticipo_aplicado, 0)}) supera el saldo disponible "
                        f"({formato_colombiano(saldo_anticipo_antes, 0)})."
                    ),
                    solution="Disminuye el anticipo aplicado o recarga saldo de anticipo.",
                    field="valor_anticipo_aplicado",
                )

            # —— Cuadre: pago + anticipo = valor neto aplicado a obligaciones ——
            disponible = _q6(total_cuentas + valor_anticipo_aplicado)
            if obligs_in and suma_neto <= 0:
                raise CxpError(
                    code="CXPEGR_006",
                    message="Las obligaciones deben tener valor neto mayor a cero.",
                    solution="Revisa los valores abonados, descuentos y retenciones de las obligaciones.",
                    field="obligaciones_pagadas",
                )
            if tipo == TipoDocumentoEgresoChoices.PAGO_EGRESO and obligs_in:
                diff = _q6(disponible - suma_neto)
                if diff < 0:
                    raise CxpError(
                        code="CXPEGR_006",
                        message="No se puede registrar más del valor pagado.",
                        solution="Reduzca el neto aplicado a obligaciones o aumente pago/anticipo.",
                        field="obligaciones_pagadas",
                    )
                if diff > 0 and not excedente_es_anticipo:
                    raise CxpError(
                        code="CXPEGR_006",
                        message="No se puede pagar menos del valor pagado.",
                        solution="Aumente el neto aplicado a obligaciones o marque el excedente como anticipo.",
                        field="obligaciones_pagadas",
                    )
                # diff > 0 con excedente_es_anticipo: el sobrante queda como anticipo del proveedor
            elif tipo == TipoDocumentoEgresoChoices.NOTA_CREDITO and obligs_in:
                # Sin caja: el crédito cubre el neto sin comparar a efectivo ni anticipo aplicado.
                pass
            elif tipo == TipoDocumentoEgresoChoices.PAGO_EGRESO and not obligs_in:
                # Solo anticipo: todo el efectivo va a saldo anticipo
                pass

            valor_excedente_calc = D("0")
            if tipo == TipoDocumentoEgresoChoices.PAGO_EGRESO and obligs_in:
                valor_excedente_calc = _q6(
                    abs(total_cuentas + valor_anticipo_aplicado - suma_neto)
                )
            numero = cls._siguiente_numero(
                bodega.id, tipo, cls._numero_solicitado_desde_payload(body)
            )

            egreso = EgresoPago.objects.create(
                bodega=bodega,
                tipo_documento_egreso=tipo,
                numero_egreso=numero,
                fecha=fecha,
                tercero=tercero,
                descripcion=descripcion,
                anulado=False,
                valor_anticipo_aplicado=valor_anticipo_aplicado,
                valor_excedente=valor_excedente_calc if obligs_in else D("0"),
                excedente_es_anticipo=excedente_es_anticipo,
                usuario=user,
            )

            for forma_id, cid, val in cuentas_rows:
                EgresoCuentaBancaria.objects.create(
                    egreso_pago=egreso,
                    forma_pago_id=forma_id,
                    cuenta_bancaria_caja_id=cid,
                    valor_pagado=val,
                )

            for ln in lineas:
                doc_cxp = ln["doc_cxp"]
                EgresoObligacionPagada.objects.create(
                    egreso_pago=egreso,
                    documento_id=doc_cxp.documento_id,
                    valor_pagado=ln["vp_saldo"],
                    valor_descuento=ln["vd"],
                    valor_retefuente=ln["rf"],
                    valor_reteica=ln["ri"],
                    ajuste_al_peso=ln["ajuste"],
                )
                if tipo == TipoDocumentoEgresoChoices.NOTA_CREDITO:
                    _ajuste_valor_notas_credito_documento(
                        doc_cxp.documento_id, _d(ln["vp"]), revertir=False
                    )

        data = cls._serialize_egreso(
            EgresoPago.objects.prefetch_related(
                Prefetch(
                    "cuentas_bancarias",
                    queryset=EgresoCuentaBancaria.objects.select_related(
                        "forma_pago", "cuenta_bancaria_caja"
                    ),
                ),
                Prefetch(
                    "obligaciones_pagadas",
                    queryset=EgresoObligacionPagada.objects.select_related(
                        "documento", "documento__cxp_documento"
                    ),
                ),
            ).get(pk=egreso.pk)
        )
        contabilidad = EgresoInterfazContabilidadService.encolar_si_aplica(user, egreso)
        data["contabilidad"] = contabilidad
        data["estado_interfaz_contabilidad"] = int(egreso.estado_interfaz_contabilidad)
        return {
            "message": "Comprobante egreso creado exitosamente",
            "data": data,
        }

    @classmethod
    def _serialize_egreso(cls, egreso: EgresoPago) -> Dict[str, Any]:
        egreso_cxp_sincronizar_estado_interfaz_si_desfasado(egreso)
        tercero = egreso.tercero
        user = egreso.usuario
        obligaciones = list(egreso.obligaciones_pagadas.all())
        cuentas_bancarias = list(egreso.cuentas_bancarias.all())
        suma_ob = sum(
            (_d(x.valor_pagado) for x in obligaciones),
            D("0"),
        )
        suma_cuentas = sum(
            (_d(x.valor_pagado) for x in cuentas_bancarias),
            D("0"),
        )
        cuentas = []
        for x in cuentas_bancarias:
            cuenta = getattr(x, "cuenta_bancaria_caja", None)
            forma = getattr(x, "forma_pago", None)
            banco_desc = (
                getattr(getattr(cuenta, "banco_caja", None), "descripcion", "") or ""
            )
            numero_cuenta = getattr(cuenta, "numero_cuenta", "") or ""
            etiqueta = " - ".join(v for v in [banco_desc, numero_cuenta] if v).strip()
            cuentas.append(
                {
                    "forma_pago": x.forma_pago_id,
                    "forma_pago_desc": getattr(forma, "descripcion", None),
                    "cuenta_bancaria_caja": x.cuenta_bancaria_caja_id,
                    "cuenta_bancaria_caja_desc": etiqueta
                    or (
                        f"Cuenta {x.cuenta_bancaria_caja_id}"
                        if x.cuenta_bancaria_caja_id
                        else None
                    ),
                    "valor_pagado": _d(x.valor_pagado),
                }
            )
        obs = []
        for x in obligaciones:
            doc = x.documento
            doc_cxp = getattr(doc, "cxp_documento", None)  # OneToOne inverso
            obs.append(
                {
                    "obligacion_id": doc_cxp.id if doc_cxp else None,
                    "factura": doc.id,
                    "factura_prefijo": doc.prefijo,
                    "factura_numero": doc.numero_documento,
                    "factura_fecha": doc.fecha,
                    "factura_fecha_vencimiento": (
                        doc_cxp.fecha_vencimiento if doc_cxp else None
                    ),
                    "factura_valor_total": (
                        _d(doc_cxp.valor_obligacion) if doc_cxp else None
                    ),
                    "factura_saldo_actual": _d(doc_cxp.saldo) if doc_cxp else None,
                    "valor_pagado": _d(x.valor_pagado),
                    "valor_descuento": _d(x.valor_descuento),
                    "valor_retefuente": _d(x.valor_retefuente),
                    "valor_reteica": _d(x.valor_reteica),
                    "ajuste_al_peso": _d(x.ajuste_al_peso),
                }
            )
        return {
            "id": egreso.id,
            "tipo_documento_egreso": (
                "comprobante_egreso"
                if egreso.tipo_documento_egreso
                == TipoDocumentoEgresoChoices.PAGO_EGRESO
                else "nota_credito"
            ),
            "bodega": egreso.bodega_id,
            "bodega_desc": getattr(egreso.bodega, "descripcion", "") or "",
            "numero_egreso": egreso.numero_egreso,
            "fecha": egreso.fecha,
            "tercero": tercero.id,
            "tercero_desc": " ".join(
                p
                for p in [
                    tercero.nombre_1,
                    tercero.nombre_2,
                    tercero.apellido_1,
                    tercero.apellido_2,
                ]
                if p
            ).strip()
            or getattr(tercero, "descripcion", "")
            or "",
            "descripcion": egreso.descripcion,
            "anulado": egreso.anulado,
            "estado_interfaz_contabilidad": egreso.estado_interfaz_contabilidad,
            "incluye_saldo_inicial_cxp": egreso_cxp_incluye_saldo_inicial(egreso),
            "contabilizacion_motor_disponible": egreso_cxp_tiene_detalle_contabilizable(
                egreso
            ),
            "valor_pagado": suma_ob,
            "valor_pagado_cuentas": suma_cuentas,
            "valor_aplicado_obligaciones": suma_ob,
            "valor_excedente": _d(egreso.valor_excedente),
            "valor_anticipo_aplicado": _d(egreso.valor_anticipo_aplicado),
            "usuario": _usuario_sin_prefijo_empresa(user),
            "created_at": egreso.created_at,
            "updated_at": egreso.updated_at,
            "valor_cuenta_bancaria": cuentas,
            "obligaciones_pagadas": obs,
        }

    @classmethod
    def anular(cls, user, egreso_id: int) -> Dict[str, Any]:
        if not user or not user.is_authenticated or not user.has_perm(cls.PERM_CANCEL):
            raise CxpError(
                code="CXPEGR_001",
                message="No tiene permiso para anular comprobantes de egreso.",
                solution="Solicita al administrador acceso para anular comprobantes.",
                field="comprobante_egreso",
                status_code=403,
            )

        with transaction.atomic(using=resolve_tenant_db_alias(user)):
            egreso = (
                EgresoPago.objects.select_for_update()
                .select_related("bodega", "tercero", "usuario")
                .prefetch_related(
                    Prefetch(
                        "cuentas_bancarias",
                        queryset=EgresoCuentaBancaria.objects.select_related(
                            "cuenta_bancaria_caja"
                        ),
                    ),
                    Prefetch(
                        "obligaciones_pagadas",
                        queryset=EgresoObligacionPagada.objects.select_related(
                            "documento"
                        ),
                    ),
                )
                .filter(pk=egreso_id)
                .first()
            )
            if not egreso:
                raise CxpError(
                    code="CXPEGR_003",
                    message="Comprobante de egreso no existe.",
                    solution="Verifica el comprobante desde el listado e intenta de nuevo.",
                    field="id",
                    status_code=404,
                )

            cls._validar_periodo(egreso.fecha)

            if egreso.anulado:
                raise CxpError(
                    code="CXPEGR_006",
                    message="Este comprobante ya fue anulado anteriormente.",
                    solution="Verifica su estado en el detalle del comprobante.",
                    field="anulado",
                )

            obligaciones = list(egreso.obligaciones_pagadas.all())
            egreso.anulado = True
            egreso.save(update_fields=["anulado", "updated_at"])
            if egreso.tipo_documento_egreso == TipoDocumentoEgresoChoices.NOTA_CREDITO:
                for det in obligaciones:
                    _ajuste_valor_notas_credito_documento(
                        det.documento_id, _d(det.valor_pagado), revertir=True
                    )

            ReversionInterfazContabilidadService.encolar_si_aplica(
                user,
                origen=ORIGEN_CXP,
                referencia_id=egreso.id,
            )

        data = cls._serialize_egreso(
            EgresoPago.objects.select_related("bodega", "tercero", "usuario")
            .prefetch_related(
                Prefetch(
                    "cuentas_bancarias",
                    queryset=EgresoCuentaBancaria.objects.select_related(
                        "cuenta_bancaria_caja"
                    ),
                ),
                Prefetch(
                    "obligaciones_pagadas",
                    queryset=EgresoObligacionPagada.objects.select_related("documento"),
                ),
            )
            .get(pk=egreso_id)
        )
        return {
            "message": "Comprobante egreso anulado exitosamente",
            "data": data,
        }

    @classmethod
    def actualizar(
        cls, user, egreso_id: int, payload: Dict[str, Any]
    ) -> Dict[str, Any]:
        """PUT/PATCH /cxp/comprobante-egreso/{id}/ — Actualiza un comprobante existente.

        Estrategia: dentro de una transacción atómica
        1. Reversa todos los impactos del comprobante original.
        2. Elimina las líneas antiguas (cuentas y obligaciones).
        3. Aplica las mismas validaciones y re-crea las líneas con los nuevos valores.
        4. Actualiza el encabezado del EgresoPago.
        """
        cls._perm(user, cls.PERM_CANCEL)
        body = payload if isinstance(payload, dict) else dict(payload)

        with transaction.atomic(using=resolve_tenant_db_alias(user)):
            egreso = (
                EgresoPago.objects.select_for_update()
                .select_related("bodega", "tercero", "usuario")
                .prefetch_related(
                    Prefetch(
                        "cuentas_bancarias",
                        queryset=EgresoCuentaBancaria.objects.select_related(
                            "forma_pago", "cuenta_bancaria_caja"
                        ),
                    ),
                    Prefetch(
                        "obligaciones_pagadas",
                        queryset=EgresoObligacionPagada.objects.select_related(
                            "documento", "documento__cxp_documento"
                        ),
                    ),
                )
                .filter(pk=egreso_id)
                .first()
            )
            if not egreso:
                raise CxpError(
                    code="CXPEGR_003",
                    message="Comprobante de egreso no existe.",
                    solution="Verifica el comprobante desde el listado e intenta de nuevo.",
                    field="id",
                    status_code=404,
                )
            if egreso.anulado:
                raise CxpError(
                    code="CXPEGR_006",
                    message="No se puede modificar un comprobante anulado.",
                    solution="Anula este comprobante y crea uno nuevo si necesitas correcciones.",
                    field="anulado",
                )

            cls._validar_periodo(egreso.fecha)

            # -- Validar y parsear la fecha nueva (si se envía) --
            fecha_raw = body.get("fecha")
            if fecha_raw in (None, ""):
                raise CxpError(
                    code="CXPEGR_006",
                    message="Debes ingresar una fecha para el comprobante.",
                    solution="Ingresa la fecha en formato YYYY-MM-DD.",
                    field="fecha",
                )
            try:
                fecha = safe_parse_date(fecha_raw)
            except (ValueError, TypeError) as exc:
                raise CxpError(
                    code="CXPEGR_006",
                    message="La fecha ingresada no tiene un formato válido.",
                    solution="Ingresa la fecha en formato YYYY-MM-DD.",
                    field="fecha",
                ) from exc

            if fecha != egreso.fecha:
                cls._validar_periodo(fecha)

            # -- Bodega --
            bodega_id = body.get("bodega")
            if bodega_id in (None, ""):
                raise CxpError(
                    code="CXPEGR_006",
                    message="Debes seleccionar una bodega.",
                    field="bodega",
                )
            try:
                bodega_pk = int(bodega_id)
            except (TypeError, ValueError) as exc:
                raise CxpError(
                    code="CXPEGR_006",
                    message="La bodega seleccionada no es válida.",
                    field="bodega",
                ) from exc
            bodega = Bodega.objects.filter(id=bodega_pk).first()
            if not bodega:
                raise CxpError(
                    code="CXPEGR_006",
                    message="La bodega seleccionada no existe.",
                    field="bodega",
                )
            if not getattr(bodega, "activo", False):
                raise CxpError(
                    code="BOD_007",
                    message="La bodega seleccionada está inactiva.",
                    field="bodega",
                )

            # -- Tercero --
            tercero_id = body.get("tercero")
            if tercero_id in (None, ""):
                raise CxpError(
                    code="CXPEGR_006",
                    message="Debes seleccionar un proveedor.",
                    field="tercero",
                )
            try:
                tercero_pk = int(tercero_id)
            except (TypeError, ValueError) as exc:
                raise CxpError(
                    code="CXPEGR_006",
                    message="El proveedor seleccionado no es válido.",
                    field="tercero",
                ) from exc
            tercero = Tercero.objects.filter(id=tercero_pk).first()
            if not tercero:
                raise CxpError(
                    code="TER_003",
                    message="El proveedor seleccionado no existe.",
                    field="tercero",
                )
            if not getattr(tercero, "activo", False):
                raise CxpError(
                    code="TER_007",
                    message="El proveedor seleccionado está inactivo.",
                    field="tercero",
                )

            descripcion = (
                (body.get("descripcion") or "").strip()
                if "descripcion" in body
                else (egreso.descripcion or "")
            )

            tipo = (
                egreso.tipo_documento_egreso
            )  # el tipo NO cambia en una actualización

            cuentas_in: List[Dict[str, Any]] = list(
                body.get("valor_cuenta_bancaria") or []
            )
            obligs_in: List[Dict[str, Any]] = list(
                body.get("obligaciones_pagadas") or []
            )

            valor_anticipo_aplicado = _parse_decimal_payload(
                body.get("valor_anticipo_aplicado"), field="valor_anticipo_aplicado"
            )
            if valor_anticipo_aplicado < 0:
                raise CxpError(
                    code="CXPEGR_006",
                    message="El anticipo aplicado no puede ser negativo.",
                    field="valor_anticipo_aplicado",
                )
            if (
                tipo == TipoDocumentoEgresoChoices.NOTA_CREDITO
                and valor_anticipo_aplicado > 0
            ):
                raise CxpError(
                    code="CXPEGR_006",
                    message="En nota crédito no se permite aplicar anticipo.",
                    solution="Deja el anticipo aplicado en cero o registra un comprobante de egreso.",
                    field="valor_anticipo_aplicado",
                )
            excedente_es_anticipo = bool(body.get("excedente_es_anticipo", True))

            header_valor = body.get("valor_pagado")
            if header_valor not in (None, ""):
                header_valor = _parse_decimal_payload(
                    header_valor, field="valor_pagado"
                )

            # ---- Eliminar líneas antiguas (saldo/anticipo: triggers en BD) ----
            obligaciones_orig = list(egreso.obligaciones_pagadas.all())
            if egreso.tipo_documento_egreso == TipoDocumentoEgresoChoices.NOTA_CREDITO:
                for det in obligaciones_orig:
                    _ajuste_valor_notas_credito_documento(
                        det.documento_id, _d(det.valor_pagado), revertir=True
                    )

            egreso.cuentas_bancarias.all().delete()
            egreso.obligaciones_pagadas.all().delete()

            # ---- Re-validar y crear nuevas líneas (misma lógica que crear) ----
            total_cuentas = D("0")
            cuentas_rows: List[Tuple[Optional[int], Optional[int], Decimal]] = []
            if tipo == TipoDocumentoEgresoChoices.PAGO_EGRESO:
                if not cuentas_in and valor_anticipo_aplicado <= 0:
                    raise CxpError(
                        code="CXPEGR_006",
                        message="Debes registrar al menos una forma de pago o aplicar anticipo.",
                        field="valor_cuenta_bancaria",
                    )
                if cuentas_in:
                    cuentas_rows, total_cuentas = _parse_lineas_tesoreria_egreso(
                        cuentas_in
                    )
                if (
                    cuentas_in
                    and header_valor is not None
                    and _q6(header_valor) != _q6(total_cuentas)
                ):
                    raise CxpError(
                        code="CXPEGR_006",
                        message="El valor pagado no coincide con la suma de las cuentas.",
                        field="valor_pagado",
                    )

            # -- Obligaciones --
            lineas: List[Dict[str, Any]] = []
            suma_neto = D("0")
            obligaciones_vistas: set = set()
            for raw in obligs_in:
                oid = raw.get("obligacion")
                if oid in (None, ""):
                    raise CxpError(
                        code="CXPEGR_006",
                        message="Cada obligación pagada debe estar seleccionada.",
                        field="obligaciones_pagadas",
                    )
                try:
                    obligacion_pk = int(oid)
                except (TypeError, ValueError) as exc:
                    raise CxpError(
                        code="CXPEGR_006",
                        message="La obligación seleccionada no es válida.",
                        field="obligaciones_pagadas",
                    ) from exc
                if obligacion_pk in obligaciones_vistas:
                    raise CxpError(
                        code="CXPEGR_006",
                        message="No se permite repetir la misma obligación.",
                        field="obligaciones_pagadas",
                    )
                doc_cxp = (
                    DocumentoCxp.objects.select_for_update()
                    .select_related("documento")
                    .filter(id=obligacion_pk)
                    .first()
                )
                if not doc_cxp:
                    raise CxpError(
                        code="CXPEGR_006",
                        message="Una de las obligaciones seleccionadas no existe.",
                        field="obligaciones_pagadas",
                    )
                doc = doc_cxp.documento
                if doc.tercero_id != tercero.id:
                    raise CxpError(
                        code="CXPEGR_006",
                        message="Hay obligaciones que no pertenecen al proveedor seleccionado.",
                        field="obligaciones_pagadas",
                    )
                if getattr(doc, "anulado", False):
                    raise CxpError(
                        code="CXPEGR_006",
                        message="No se puede pagar una obligación cuyo documento está anulado.",
                        field="obligaciones_pagadas",
                    )
                saldo_ob = _q6(doc_cxp.saldo)
                if saldo_ob <= 0:
                    raise CxpError(
                        code="CXPEGR_006",
                        message="La obligación no tiene saldo.",
                        solution="Seleccione una obligación con saldo pendiente.",
                        field="obligaciones_pagadas",
                    )
                vp = _parse_decimal_payload(
                    raw.get("valor_pagado"), field="obligaciones_pagadas"
                )
                if vp <= 0:
                    raise CxpError(
                        code="CXPEGR_006",
                        message="El valor abonado de la obligación debe ser mayor que cero.",
                        field="obligaciones_pagadas",
                    )
                if vp > saldo_ob:
                    raise CxpError(
                        code="CXPEGR_006",
                        message=(
                            "El valor pagado "
                            f"{formato_colombiano(vp, 0)} supera el saldo de la obligación "
                            f"{formato_colombiano(saldo_ob, 0)}."
                        ),
                        solution="Disminuye el valor pagado.",
                        field="obligaciones_pagadas",
                    )
                vd = _parse_decimal_payload(
                    raw.get("valor_descuento"), field="obligaciones_pagadas"
                )
                rf = _parse_decimal_payload(
                    raw.get("valor_retefuente"), field="obligaciones_pagadas"
                )
                ri = _parse_decimal_payload(
                    raw.get("valor_reteica"), field="obligaciones_pagadas"
                )
                if vd + rf + ri > vp:
                    raise CxpError(
                        code="CXPEGR_006",
                        message="La suma de descuentos y retenciones no puede ser mayor al valor abonado.",
                        field="obligaciones_pagadas",
                    )
                net = cls._neto_linea(vp, vd, rf, ri)
                ajuste_linea, vp_saldo = _ajuste_y_valor_saldo_linea_pago(
                    saldo_ob, vp, tipo
                )
                lineas.append(
                    {
                        "doc_cxp": doc_cxp,
                        "vp": vp,
                        "vp_saldo": vp_saldo,
                        "ajuste": ajuste_linea,
                        "vd": vd,
                        "rf": rf,
                        "ri": ri,
                        "net": net,
                    }
                )
                obligaciones_vistas.add(obligacion_pk)
                suma_neto += net

            # -- Anticipo disponible --
            ant_row = (
                SaldoAnticipoTerceroCxp.objects.select_for_update()
                .filter(anio=fecha.year, mes=fecha.month, tercero_id=tercero.id)
                .first()
            )
            saldo_anticipo_antes = _q6(ant_row.saldo) if ant_row else D("0")
            if valor_anticipo_aplicado > saldo_anticipo_antes:
                raise CxpError(
                    code="CXPEGR_006",
                    message=(
                        "El anticipo aplicado "
                        f"({formato_colombiano(valor_anticipo_aplicado, 0)}) supera el saldo disponible "
                        f"({formato_colombiano(saldo_anticipo_antes, 0)})."
                    ),
                    solution="Disminuye el anticipo aplicado o recarga saldo de anticipo.",
                    field="valor_anticipo_aplicado",
                )

            # -- Cuadre --
            disponible = _q6(total_cuentas + valor_anticipo_aplicado)
            if obligs_in and suma_neto <= 0:
                raise CxpError(
                    code="CXPEGR_006",
                    message="Las obligaciones deben tener valor neto mayor a cero.",
                    solution="Revisa los valores abonados, descuentos y retenciones de las obligaciones.",
                    field="obligaciones_pagadas",
                )
            if tipo == TipoDocumentoEgresoChoices.PAGO_EGRESO and obligs_in:
                diff = _q6(disponible - suma_neto)
                if diff < 0:
                    raise CxpError(
                        code="CXPEGR_006",
                        message="No se puede registrar más del valor pagado.",
                        field="obligaciones_pagadas",
                    )
                if diff > 0 and not excedente_es_anticipo:
                    raise CxpError(
                        code="CXPEGR_006",
                        message="No se puede pagar menos del valor pagado.",
                        solution="Aumente el neto aplicado a obligaciones o marque el excedente como anticipo.",
                        field="obligaciones_pagadas",
                    )
            elif tipo == TipoDocumentoEgresoChoices.NOTA_CREDITO and obligs_in:
                pass
            elif tipo == TipoDocumentoEgresoChoices.PAGO_EGRESO and not obligs_in:
                pass

            valor_excedente_calc = D("0")
            if tipo == TipoDocumentoEgresoChoices.PAGO_EGRESO and obligs_in:
                valor_excedente_calc = _q6(
                    abs(total_cuentas + valor_anticipo_aplicado - suma_neto)
                )

            # -- Guardar nuevas líneas --
            for forma_id, cid, val in cuentas_rows:
                EgresoCuentaBancaria.objects.create(
                    egreso_pago=egreso,
                    forma_pago_id=forma_id,
                    cuenta_bancaria_caja_id=cid,
                    valor_pagado=val,
                )

            for ln in lineas:
                doc_cxp = ln["doc_cxp"]
                EgresoObligacionPagada.objects.create(
                    egreso_pago=egreso,
                    documento_id=doc_cxp.documento_id,
                    valor_pagado=ln["vp_saldo"],
                    valor_descuento=ln["vd"],
                    valor_retefuente=ln["rf"],
                    valor_reteica=ln["ri"],
                    ajuste_al_peso=ln["ajuste"],
                )
                if tipo == TipoDocumentoEgresoChoices.NOTA_CREDITO:
                    _ajuste_valor_notas_credito_documento(
                        doc_cxp.documento_id, _d(ln["vp"]), revertir=False
                    )

            # -- Actualizar encabezado --
            egreso.fecha = fecha
            egreso.bodega = bodega
            egreso.tercero = tercero
            egreso.descripcion = descripcion
            egreso.valor_anticipo_aplicado = valor_anticipo_aplicado
            egreso.valor_excedente = valor_excedente_calc if obligs_in else D("0")
            egreso.excedente_es_anticipo = excedente_es_anticipo
            egreso.save(
                update_fields=[
                    "fecha",
                    "bodega",
                    "tercero",
                    "descripcion",
                    "valor_anticipo_aplicado",
                    "valor_excedente",
                    "excedente_es_anticipo",
                    "updated_at",
                ]
            )

        data = cls._serialize_egreso(
            EgresoPago.objects.prefetch_related(
                Prefetch(
                    "cuentas_bancarias",
                    queryset=EgresoCuentaBancaria.objects.select_related(
                        "forma_pago", "cuenta_bancaria_caja"
                    ),
                ),
                Prefetch(
                    "obligaciones_pagadas",
                    queryset=EgresoObligacionPagada.objects.select_related(
                        "documento", "documento__cxp_documento"
                    ),
                ),
            ).get(pk=egreso.pk)
        )
        return {
            "message": "Comprobante egreso actualizado exitosamente",
            "data": data,
        }

    @classmethod
    def eliminar(cls, user, egreso_id: int) -> Dict[str, Any]:
        if not user or not user.is_authenticated or not user.has_perm(cls.PERM_DELETE):
            raise CxpError(
                code="CXPEGR_001",
                message="No tiene permiso para eliminar comprobante de egreso.",
                solution="Solicita al administrador acceso para eliminar comprobantes.",
                field="comprobante_egreso",
                status_code=403,
            )

        with transaction.atomic(using=resolve_tenant_db_alias(user)):
            egreso = (
                EgresoPago.objects.select_for_update()
                .select_related("bodega", "tercero", "usuario")
                .prefetch_related(
                    Prefetch(
                        "cuentas_bancarias",
                        queryset=EgresoCuentaBancaria.objects.select_related(
                            "cuenta_bancaria_caja"
                        ),
                    ),
                    Prefetch(
                        "obligaciones_pagadas",
                        queryset=EgresoObligacionPagada.objects.select_related(
                            "documento"
                        ),
                    ),
                )
                .filter(pk=egreso_id)
                .first()
            )
            if not egreso:
                raise CxpError(
                    code="CXPEGR_003",
                    message="Comprobante de egreso no existe.",
                    solution="Verifica el comprobante desde el listado e intenta de nuevo.",
                    field="id",
                    status_code=404,
                )

            cls._validar_periodo(egreso.fecha)

            obligaciones = list(egreso.obligaciones_pagadas.all())
            if egreso.tipo_documento_egreso == TipoDocumentoEgresoChoices.NOTA_CREDITO:
                for det in obligaciones:
                    _ajuste_valor_notas_credito_documento(
                        det.documento_id, _d(det.valor_pagado), revertir=True
                    )

            data = cls._serialize_egreso(egreso)
            numero = egreso.numero_egreso
            bodega_id = egreso.bodega_id
            tipo_doc = egreso.tipo_documento_egreso
            ReversionInterfazContabilidadService.revertir_egreso_cxp_al_eliminar(
                user, egreso.id
            )
            egreso.delete()
            cls._decrementar_consecutivo_si_es_ultimo(bodega_id, tipo_doc, numero)

        return {
            "message": "Comprobante egreso eliminado exitosamente",
            "data": data,
        }

    @classmethod
    def listar(
        cls,
        user,
        *,
        fecha: Optional[str] = None,
        tipo: Optional[str] = None,
        search: Optional[str] = None,
        anulado: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """
        GET /cxp/comprobante-egreso/ — Lista comprobantes filtrados por fecha, tipo,
        search y/o anulado.
        """
        cls._perm(user, cls.PERM_VIEW)
        qs = EgresoPago.objects.select_related(
            "bodega", "tercero", "usuario"
        ).prefetch_related(
            Prefetch(
                "obligaciones_pagadas",
                queryset=EgresoObligacionPagada.objects.select_related("documento"),
            ),
            "cuentas_bancarias",
        )
        if fecha:
            qs = qs.filter(fecha=fecha)
        if tipo:
            from ewoa.cxp.models.egreso_pago import TipoDocumentoEgresoChoices as _T

            tipo_lower = (tipo or "").strip().lower()
            if tipo_lower in (
                "comprobante-egreso",
                "comprobante_egreso",
                "pago",
                "egreso",
            ):
                qs = qs.filter(tipo_documento_egreso=_T.PAGO_EGRESO)
            elif tipo_lower in ("nota_credito", "nota-credito", "nota crédito"):
                qs = qs.filter(tipo_documento_egreso=_T.NOTA_CREDITO)
        if anulado is not None:
            qs = qs.filter(anulado=anulado)
        if search:
            from django.db.models import Q

            qs = qs.filter(
                Q(tercero__descripcion__icontains=search)
                | Q(numero_egreso__icontains=search)
                | Q(descripcion__icontains=search)
            )
        qs = qs.order_by("-fecha", "-id")
        return {
            "message": "ok",
            "data": [cls._serialize_egreso(e) for e in qs],
        }

    @classmethod
    def obtener(
        cls,
        user,
        egreso_id: int,
        *,
        export: Optional[str] = None,
        request=None,
    ):
        cls._perm(user, cls.PERM_VIEW)
        egreso = (
            EgresoPago.objects.select_related("bodega", "tercero", "usuario")
            .prefetch_related(
                Prefetch(
                    "cuentas_bancarias",
                    queryset=EgresoCuentaBancaria.objects.select_related(
                        "cuenta_bancaria_caja"
                    ),
                ),
                Prefetch(
                    "obligaciones_pagadas",
                    queryset=EgresoObligacionPagada.objects.select_related(
                        "documento", "documento__cxp_documento"
                    ),
                ),
            )
            .filter(pk=egreso_id)
            .first()
        )
        if not egreso:
            raise CxpError(
                code="CXPEGR_003",
                message="Comprobante de egreso no existe.",
                solution="Verifique el comprobante desde el listado e intente nuevamente.",
                field="id",
                status_code=404,
            )
        data = cls._serialize_egreso(egreso)
        if export == "excel":
            return cls._export_excel(data)
        if export in ("pdf", "imprimir", "true", "1"):
            return cls._export_pdf(data, egreso, request=request, user=user)
        return {"message": "Comprobante de egreso", "data": data}

    @classmethod
    def _export_excel(cls, data: Dict[str, Any]) -> FileResponse:
        import xlsxwriter  # type: ignore[import-not-found]

        bio = BytesIO()
        book = xlsxwriter.Workbook(bio, {"in_memory": True})
        sh = book.add_worksheet("Egreso")
        sh.write(0, 0, "Comprobante de egreso CxP")
        row = 2
        for k, v in data.items():
            if isinstance(v, (list, dict)):
                continue
            sh.write(row, 0, str(k))
            sh.write(row, 1, str(v))
            row += 1
        sh.write(row + 1, 0, "Cuentas bancarias / caja")
        row2 = row + 2
        for c in data.get("valor_cuenta_bancaria") or []:
            sh.write(row2, 0, str(c.get("cuenta_bancaria_caja", "")))
            sh.write(row2, 1, str(c.get("valor_pagado", "")))
            row2 += 1
        sh.write(row2 + 1, 0, "Obligaciones pagadas")
        row3 = row2 + 2
        for o in data.get("obligaciones_pagadas") or []:
            for i, (_, ov) in enumerate(o.items()):
                sh.write(row3, i, str(ov))
            row3 += 1
        book.close()
        bio.seek(0)
        resp = FileResponse(
            bio,
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        resp["Content-Disposition"] = (
            'attachment; filename="comprobante_egreso_cxp.xlsx"'
        )
        return resp

    @classmethod
    def _export_pdf(
        cls, data: Dict[str, Any], egreso: EgresoPago, *, request=None, user=None
    ) -> FileResponse:
        contexto_impresion = cls._resolver_contexto_impresion(
            request=request, user=user
        )
        empresa = DocumentoImpresionService.get_datos_empresa(contexto_impresion)
        ctx = {
            "data": data,
            "empresa": empresa,
            "logo_base64": DocumentoImpresionService.get_logo(contexto_impresion),
            "egreso": egreso,
            "fecha_generacion": timezone.now(),
        }
        html = render_to_string("pdf_templates/comprobante_egreso_cxp.html", ctx)
        try:
            pdf = HTML(string=html).write_pdf()
        except Exception as exc:  # noqa: BLE001
            logger.exception("PDF egreso CxP")
            raise CxpError(
                code="CXPEGR_006",
                message="Error al generar PDF.",
                solution="Intente nuevamente o contacte soporte.",
                field="imprimir",
                status_code=500,
            ) from exc
        out = FileResponse(BytesIO(pdf), content_type="application/pdf")
        out["Content-Disposition"] = f'inline; filename="egreso_cxp_{egreso.id}.pdf"'
        return out

    @staticmethod
    def _validate_emails_requeridos(payload: Dict[str, Any]) -> List[str]:
        emails = payload.get("emails")
        if not isinstance(emails, list) or not emails:
            raise CxpError(
                code="CXPEGR_006",
                message="El campo emails es requerido.",
                solution="Envíe al menos un correo válido.",
                field="emails",
            )
        out: List[str] = []
        for email in emails:
            if not isinstance(email, str) or not email.strip():
                raise CxpError(
                    code="CXPEGR_006",
                    message="El campo emails contiene un valor inválido.",
                    solution="Use solo correos electrónicos válidos.",
                    field="emails",
                )
            correo = email.strip()
            try:
                validate_email(correo)
            except ValidationError as exc:
                raise CxpError(
                    code="CXPEGR_006",
                    message="El campo emails contiene un valor inválido.",
                    solution="Use solo correos electrónicos válidos.",
                    field="emails",
                ) from exc
            out.append(correo)
        return out

    @classmethod
    def _generar_pdf_comprobante_bytes(
        cls, egreso: EgresoPago, *, request=None, user=None
    ) -> bytes:
        data = cls._serialize_egreso(egreso)
        contexto_impresion = cls._resolver_contexto_impresion(
            request=request, user=user
        )
        empresa = DocumentoImpresionService.get_datos_empresa(contexto_impresion)
        ctx = {
            "data": data,
            "empresa": empresa,
            "logo_base64": DocumentoImpresionService.get_logo(contexto_impresion),
            "egreso": egreso,
            "fecha_generacion": timezone.now(),
        }
        html = render_to_string("pdf_templates/comprobante_egreso_cxp.html", ctx)
        try:
            return HTML(string=html).write_pdf()
        except Exception as exc:  # noqa: BLE001
            logger.exception("PDF egreso CxP")
            raise CxpError(
                code="CXPEGR_006",
                message="No fue posible generar la impresión del comprobante.",
                solution="Intente nuevamente o contacte soporte.",
                field="imprimir",
                status_code=500,
            ) from exc

    @classmethod
    def enviar_comprobante_por_email(
        cls,
        user,
        egreso_id: int,
        payload: Dict[str, Any],
        *,
        request=None,
    ) -> Dict[str, Any]:
        if not user or not user.is_authenticated or not user.has_perm(cls.PERM_VIEW):
            raise CxpError(
                code="CXPEGR_001",
                message="No tiene permiso para enviar comprobantes de egreso por correo.",
                solution="Solicite al administrador acceso para enviar comprobantes por correo.",
                field="comprobante_egreso",
                status_code=403,
            )

        egreso = (
            EgresoPago.objects.select_related("bodega", "tercero", "usuario")
            .prefetch_related(
                Prefetch(
                    "cuentas_bancarias",
                    queryset=EgresoCuentaBancaria.objects.select_related(
                        "cuenta_bancaria_caja"
                    ),
                ),
                Prefetch(
                    "obligaciones_pagadas",
                    queryset=EgresoObligacionPagada.objects.select_related("documento"),
                ),
            )
            .filter(pk=egreso_id)
            .first()
        )
        if not egreso:
            raise CxpError(
                code="CXPEGR_003",
                message="Comprobante de egreso no existe.",
                solution="Verifique el comprobante desde el listado e intente nuevamente.",
                field="id",
                status_code=404,
            )

        emails = cls._validate_emails_requeridos(payload)
        pdf_bytes = cls._generar_pdf_comprobante_bytes(
            egreso,
            request=request,
            user=user,
        )

        tercero_nombre = (
            egreso.tercero.nombre_persona_o_empresa
            if getattr(egreso, "tercero", None)
            else "Proveedor"
        )
        empresa = getattr(user, "empresa", None)
        empresa_nombre = getattr(empresa, "razon_social", "Empresa")
        empresa_correo = getattr(empresa, "email", "N/A")
        asunto = f"{empresa_nombre}: Comprobante de egreso #{egreso.numero_egreso}"
        cuerpo = (
            "Cordial saludo.\n\n"
            "Adjunto a este correo encontrará el comprobante de egreso correspondiente al pago realizado.\n\n"
            "Agradecemos su atención y quedamos atentos a cualquier inquietud o requerimiento adicional.\n\n"
            "Nota: Este correo electrónico fue enviado desde una dirección de solo envío. "
            "Las respuestas a este mensaje no serán leídas."
        )
        nombre_archivo = f"comprobante_egreso_{egreso.numero_egreso}.pdf"

        empresa_id = empresa.id if empresa else 0
        from ewoa.common.models.envio_correo_documento import (
            OrigenEnvioCorreoDocumentoChoices,
        )
        from ewoa.common.services.correo_documento_envio_cupo_service import (
            registrar_envio_correo_documento_exitoso,
            validar_cupo_antes_envio_correo_documento,
        )
        from ewoa.inventory.errors.errores_documento import DocumentoEnvioCorreoError

        try:
            validar_cupo_antes_envio_correo_documento(
                empresa_id=empresa_id,
                using_db=None,
                cantidad_destinatarios=len(emails),
            )
        except DocumentoEnvioCorreoError as exc:
            err = (
                exc.detail.get("errors", [{}])[0]
                if isinstance(exc.detail, dict)
                else {}
            )
            raise CxpError(
                code=err.get("code", "CXPEGR_007"),
                message=err.get("message", "Límite de envíos por correo alcanzado."),
                solution=err.get("solution", "Intente más tarde."),
                field="emails",
                status_code=400,
            ) from exc

        try:
            if len(emails) == 1:
                resultado = EnvioCorreo.enviar_correo_servidor_oceanic(
                    correos=emails,
                    asunto=asunto,
                    mensaje=cuerpo,
                    pdf_bytes=pdf_bytes,
                    nombre_archivo=nombre_archivo,
                    tercero_nombre=tercero_nombre,
                    empresa_correo=empresa_correo,
                )
            else:
                resultado = {}
                for correo in emails:
                    resultado = EnvioCorreo.enviar_correo_servidor_oceanic(
                        correos=[correo],
                        asunto=asunto,
                        mensaje=cuerpo,
                        pdf_bytes=pdf_bytes,
                        nombre_archivo=nombre_archivo,
                        tercero_nombre=tercero_nombre,
                        empresa_correo=empresa_correo,
                    )
            registrar_envio_correo_documento_exitoso(
                origen=OrigenEnvioCorreoDocumentoChoices.CXP,
                referencia_id=egreso.id,
                cantidad_destinatarios=len(emails),
            )
            return {
                "message": "Comprobante de Egreso enviado exitosamente",
                "data": {"respuesta": str(resultado)},
            }
        except Exception as exc:  # noqa: BLE001
            logger.exception("Error enviando comprobante por correo")
            raise CxpError(
                code="CXPEGR_006",
                message="No fue posible enviar el comprobante por correo.",
                solution="Verifique los correos e intente nuevamente.",
                field="emails",
                status_code=500,
            ) from exc
