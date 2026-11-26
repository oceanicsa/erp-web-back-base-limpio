"""
Servicio de recibo de caja CxC.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from io import BytesIO
from typing import Any, Dict, List

from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import IntegrityError
from django.http import FileResponse
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.translation import gettext as _
from weasyprint import HTML

from ewoa.common.models.periodo import EstadoPeriodoChoices, Periodo
from ewoa.common.models.tercero import Tercero
from ewoa.common.services.consecutivo_hueco_service import (
    consecutivo_tras_eliminar_ultimo,
    max_numero_serie,
    siguiente_consecutivo_max_mas_uno,
)
from ewoa.common.utils.enviar_correo import EnvioCorreo
from ewoa.contabilidad.constants.eventos_contabilidad import ORIGEN_CXC
from ewoa.contabilidad.services.reversion_interfaz_contabilidad_service import (
    ReversionInterfazContabilidadService,
)
from ewoa.core.tenant_transaction import atomic_tenant
from ewoa.core.utils.exporter_excel_pdf import ExportarFormato, exportar_generico
from ewoa.cxc.errors.errores_catalogos_cxc import CxcCatalogoError
from ewoa.cxc.models import (
    ConsecutivoNotaCreditoCxc,
    ConsecutivoReciboCxc,
    CuentaBancariaCaja,
    DocumentoCxc,
    ReciboCaja,
    ReciboCuentaBancaria,
    ReciboFacturaPagada,
    SaldoAnticipoTercero,
)
from ewoa.cxc.serializers.recibo_cxc import ReciboCajaReadSerializer
from ewoa.cxc.services.catalogos_cxc_service import saldo_cxc_a_fecha
from ewoa.cxc.services.configuracion_cxc_service import ConfiguracionCxcService
from ewoa.cxc.services.recibo_interfaz_contabilidad_service import (
    ReciboInterfazContabilidadService,
)
from ewoa.cxc.utils.tercero_documento_cxc import (
    q_documento_pertenece_tercero_cxc,
    tercero_id_cxc_desde_documento,
)
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.documentos import Documento
from ewoa.inventory.models.forma_pago import FormaDePago
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)
from ewoa.inventory.utils.cartera_importacion_externo import (
    extraer_referencia_importacion,
)
from ewoa.utils.date_utils import safe_parse_date
from ewoa.utils.formatters import formato_colombiano

TIPO_DOC_RECIBO = "recibo"
TIPO_DOC_NOTA_CREDITO = "nota_credito"
TIPO_DOC_NOTA_DEBITO = "nota_debito"
TIPOS_DOC_VALIDOS = {TIPO_DOC_RECIBO, TIPO_DOC_NOTA_CREDITO, TIPO_DOC_NOTA_DEBITO}

# Respuesta create_recibo: mensaje y data["naturaleza_creacion"] (solo caja / anticipo explicado, H-011).
MSG_CXC_RECIBO_OTRO_DOC_CREADO = "Recibo creado exitosamente"
MSG_CXC_RECIBO_SOLO_EXCEDENTE = (
    "Recibo creado: el dinero en caja quedó a favor del cliente (anticipo o saldo a favor) "
    "porque no se aplicó a facturas. Revise el detalle o el saldo de anticipo."
)
MSG_CXC_RECIBO_PAGO_CON_EXCEDENTE = "Recibo creado: se aplicó pago a factura(s) y un remanente quedó a favor (anticipo o saldo a favor)."
MSG_CXC_RECIBO_PAGO_A_FACTURAS = (
    "Recibo creado: el pago se registró en la(s) factura(s) del detalle."
)
NAT_CXC_OTRO_DOC = "otro_documento"
NAT_CXC_RECIBO_SOLO_EXCEDENTE = "recibo_solo_anticipo_excedente"
NAT_CXC_RECIBO_PAGO_EXC = "recibo_pago_con_excedente"
NAT_CXC_RECIBO_PAGO_FACTURAS = "recibo_pago_a_facturas"

logger = logging.getLogger(__name__)


@dataclass
class DetalleCuentaDTO:
    """
    Línea de tesorería: forma_pago (preferido) y/o cuenta_bancaria_caja
    (legado/dispersión).
    """

    valor_recibido: Decimal
    forma_pago_id: int | None = None
    cuenta_bancaria_caja_id: int | None = None


@dataclass
class DetalleFacturaDTO:
    documento_id: int
    valor_pagado: Decimal
    valor_descuento: Decimal
    valor_retefuente: Decimal
    valor_reteica: Decimal
    ajuste_al_peso: Decimal


@dataclass
class _ParsedCreateRecibo:
    """
    Estado validado del payload de creación (solo uso interno del servicio).
    """

    tipo_documento: str
    bodega: Bodega
    fecha: date
    tercero: Tercero
    descripcion: str
    cuentas: List[DetalleCuentaDTO]
    facturas: List[DetalleFacturaDTO]


class ReciboCxcService:
    """
    Operaciones de recibo CxC.
    """

    def _translate_create_recibo_integrity_error(
        self,
        exc: IntegrityError,
        *,
        tipo_documento: str | None = None,
        bodega_prefijo: str | None = None,
        numero_recibo: int | None = None,
    ) -> CxcCatalogoError:
        """
        Mapea errores de BD a mensajes claros para usuario final.
        """
        raw = str(exc).lower()
        cause = getattr(exc, "__cause__", None)
        diag = getattr(cause, "diag", None)
        constraint_name = (
            getattr(diag, "constraint_name", None).lower()
            if getattr(diag, "constraint_name", None)
            else ""
        )

        if (
            "cxc_uq_recibo_bodega_tipo_numero" in raw
            or "cxc_uq_recibo_bodega_tipo_numero" in constraint_name
        ):
            tipo_doc_txt = {
                TIPO_DOC_RECIBO: "recibo",
                TIPO_DOC_NOTA_CREDITO: "nota crédito",
                TIPO_DOC_NOTA_DEBITO: "nota débito",
            }.get(tipo_documento or "", "documento")
            prefijo = (bodega_prefijo or "").strip() or "N/A"
            numero = str(numero_recibo) if numero_recibo is not None else "N/A"
            return CxcCatalogoError(
                code="CXCREC_006",
                message=(
                    "No fue posible crear el recibo porque ya existe un "
                    f"{tipo_doc_txt} con consecutivo {prefijo}-{numero}."
                ),
                solution=(
                    "Por favor, revise y modifique el consecutivo de la bodega, "
                    "luego intente nuevamente."
                ),
                field="numero_recibo",
            )

        return CxcCatalogoError(
            code="CXCREC_006",
            message="No fue posible crear el recibo.",
            solution="Reintente la operación. Si el problema continúa, contacte soporte.",
            field="recibo",
        )

    def _validate_permission(self, user, action: str) -> None:
        permission = f"cxc.{action}_recibocaja"
        if not user or not user.is_authenticated or not user.has_perm(permission):
            raise CxcCatalogoError(
                code="CXCREC_001",
                message="No tiene permiso.",
                solution="Solicite permisos al administrador del sistema.",
                field="recibo",
                status_code=403,
            )

    def _validate_periodo_abierto(self, fecha: date, field: str = "fecha") -> None:
        periodo = Periodo.objects.filter(anio=fecha.year, mes=fecha.month).first()
        if not periodo:
            raise CxcCatalogoError(
                code="PER_003",
                message="Periodo no existe.",
                solution="Cree el periodo para la fecha indicada.",
                field=field,
            )
        if periodo.estado != EstadoPeriodoChoices.ABIERTO:
            raise CxcCatalogoError(
                code="PER_007",
                message="Periodo cerrado.",
                solution="Abra el periodo para realizar la operación.",
                field=field,
            )

    def _validate_tipo_documento(self, raw: Any) -> str:
        tipo = str(raw or "").strip().lower()
        if tipo not in TIPOS_DOC_VALIDOS:
            raise CxcCatalogoError(
                code="CXCREC_006",
                message="tipo_documento inválido.",
                solution="Use recibo, nota_credito o nota_debito.",
                field="tipo_documento",
            )
        return tipo

    def _validate_fecha(self, raw: Any) -> date:
        if raw in (None, ""):
            raise CxcCatalogoError(
                code="PER_003",
                message="La fecha es requerida.",
                solution="Ingrese la fecha del recibo.",
                field="fecha",
            )
        try:
            fecha = safe_parse_date(raw)
        except ValueError as exc:
            raise CxcCatalogoError(
                code="PER_003",
                message="Formato de fecha inválido.",
                solution="Use formato YYYY-MM-DD.",
                field="fecha",
            ) from exc
        self._validate_periodo_abierto(fecha, field="fecha")
        return fecha

    def _validate_bodega(self, bodega_id: Any) -> Bodega:
        bodega = Bodega.objects.filter(id=bodega_id).first()
        if not bodega:
            raise CxcCatalogoError(
                code="BOD_003",
                message="Bodega no existe.",
                solution="Seleccione una bodega válida.",
                field="bodega",
            )
        if not bodega.activo:
            raise CxcCatalogoError(
                code="BOD_007",
                message="Bodega inactiva.",
                solution="Seleccione una bodega activa.",
                field="bodega",
            )
        return bodega

    def _validate_tercero(self, tercero_id: Any) -> Tercero:
        tercero = Tercero.objects.filter(id=tercero_id).first()
        if not tercero:
            raise CxcCatalogoError(
                code="TER_003",
                message="Tercero no existe.",
                solution="Seleccione un tercero válido.",
                field="tercero",
            )
        if not tercero.activo:
            raise CxcCatalogoError(
                code="TER_007",
                message="Tercero inactivo.",
                solution="Seleccione un tercero activo.",
                field="tercero",
            )
        return tercero

    def _to_decimal_non_negative(self, value: Any, field: str) -> Decimal:
        try:
            dec = Decimal(str(value))
        except Exception as exc:  # noqa: BLE001
            raise CxcCatalogoError(
                code="CXCREC_006",
                message=f"{field} debe ser numérico.",
                solution=f"Ingrese un valor válido para {field}.",
                field=field,
            ) from exc
        if dec < 0:
            raise CxcCatalogoError(
                code="CXCREC_006",
                message=f"{field} no puede ser negativo.",
                solution=f"Ingrese un valor mayor o igual a 0 para {field}.",
                field=field,
            )
        return dec

    def _to_decimal_positive(self, value: Any, field: str) -> Decimal:
        dec = self._to_decimal_non_negative(value, field)
        if dec <= 0:
            raise CxcCatalogoError(
                code="CXCREC_006",
                message=f"{field} debe ser mayor a 0.",
                solution=f"Ingrese un valor mayor a 0 para {field}.",
                field=field,
            )
        return dec

    def _parse_detalles_cuentas(
        self, raw: Any, *, requerido: bool = True
    ) -> List[DetalleCuentaDTO]:
        if raw in (None, ""):
            if not requerido:
                return []
            raise CxcCatalogoError(
                code="CXCREC_006",
                message="valor_cuenta_bancaria es requerido.",
                solution="Envíe al menos una forma de pago con valor.",
                field="valor_cuenta_bancaria",
            )
        if not isinstance(raw, list):
            raise CxcCatalogoError(
                code="CXCREC_006",
                message="valor_cuenta_bancaria debe ser una lista.",
                solution="Envíe los detalles de cobro en una lista.",
                field="valor_cuenta_bancaria",
            )
        if not raw:
            if not requerido:
                return []
            raise CxcCatalogoError(
                code="CXCREC_006",
                message="valor_cuenta_bancaria es requerido.",
                solution="Envíe al menos una forma de pago con valor.",
                field="valor_cuenta_bancaria",
            )
        out: List[DetalleCuentaDTO] = []
        formas_usadas: set[int] = set()
        cuentas_usadas: set[int] = set()
        for row in raw:
            if not isinstance(row, dict):
                raise CxcCatalogoError(
                    code="CXCREC_006",
                    message="Cada detalle de cobro debe ser un objeto.",
                    solution="Revise la estructura de valor_cuenta_bancaria.",
                    field="valor_cuenta_bancaria",
                )
            forma_id_raw = row.get("forma_pago")
            cuenta_id_raw = row.get("cuenta_bancaria_caja")
            forma_pago_id: int | None = None
            cuenta_bancaria_caja_id: int | None = None

            if forma_id_raw not in (None, ""):
                try:
                    forma_pago_id = int(forma_id_raw)
                except (TypeError, ValueError):
                    raise CxcCatalogoError(
                        code="CXCREC_006",
                        message="forma_pago inválida.",
                        solution="Envíe el id numérico de la forma de pago.",
                        field="forma_pago",
                    ) from None
                forma = FormaDePago.objects.filter(id=forma_pago_id).first()
                if not forma:
                    raise CxcCatalogoError(
                        code="CXCREC_006",
                        message="La forma de pago no existe.",
                        solution="Seleccione una forma de pago activa.",
                        field="forma_pago",
                    )
                if not forma.activo:
                    raise CxcCatalogoError(
                        code="CXCREC_006",
                        message="La forma de pago está inactiva.",
                        solution="Use formas de pago activas.",
                        field="forma_pago",
                    )
                if forma_pago_id in formas_usadas:
                    raise CxcCatalogoError(
                        code="CXCREC_006",
                        message="No se permite repetir la misma forma de pago.",
                        solution="Combine los montos en una sola línea por forma de pago.",
                        field="forma_pago",
                    )
                formas_usadas.add(forma_pago_id)

            if cuenta_id_raw not in (None, ""):
                try:
                    cuenta_bancaria_caja_id = int(cuenta_id_raw)
                except (TypeError, ValueError):
                    raise CxcCatalogoError(
                        code="CTABAN_003",
                        message="Cuenta Bancaria no existe.",
                        solution="Verifique las cuentas enviadas.",
                        field="cuenta_bancaria_caja",
                    ) from None
                cuenta = CuentaBancariaCaja.objects.filter(
                    id=cuenta_bancaria_caja_id
                ).first()
                if not cuenta:
                    raise CxcCatalogoError(
                        code="CTABAN_003",
                        message="Cuenta Bancaria no existe.",
                        solution="Verifique las cuentas enviadas.",
                        field="cuenta_bancaria_caja",
                    )
                if not cuenta.activo:
                    raise CxcCatalogoError(
                        code="CTABAN_007",
                        message="Cuenta Bancaria inactiva.",
                        solution="Use cuentas bancarias activas.",
                        field="cuenta_bancaria_caja",
                    )
                if cuenta_bancaria_caja_id in cuentas_usadas:
                    raise CxcCatalogoError(
                        code="CXCREC_006",
                        message="No se permite repetir la misma cuenta bancaria/caja.",
                        solution="Combine los montos en una sola línea por cuenta.",
                        field="cuenta_bancaria_caja",
                    )
                cuentas_usadas.add(cuenta_bancaria_caja_id)

            if forma_pago_id is None and cuenta_bancaria_caja_id is None:
                raise CxcCatalogoError(
                    code="CXCREC_006",
                    message="Cada línea de cobro debe indicar forma de pago.",
                    solution="Seleccione la forma de pago (o cuenta bancaria legado).",
                    field="forma_pago",
                )

            out.append(
                DetalleCuentaDTO(
                    forma_pago_id=forma_pago_id,
                    cuenta_bancaria_caja_id=cuenta_bancaria_caja_id,
                    valor_recibido=self._to_decimal_positive(
                        row.get("valor_recibido"),
                        "valor_recibido",
                    ),
                )
            )
        return out

    def _resolver_documento_id_desde_fila(self, row: Dict[str, Any]) -> int:
        """Resuelve el id de `inm_documento` para aplicar el pago.

        - `factura`: id de **DocumentoCxc** (mismo ``id`` que devuelve ``/cxc/facturas-con-saldo/``).
        - `documento`: id de **inm_documento** si existe esa fila; si no existe, se intenta
          como id de **DocumentoCxc** (compatibilidad con frontends que reutilizan el mismo
          campo con el ``id`` de la lista de facturas con saldo).
        """
        leg = row.get("factura")
        if leg not in (None, ""):
            cxc = DocumentoCxc.objects.filter(id=int(leg)).only("documento_id").first()
            if cxc:
                return int(cxc.documento_id)
            raise CxcCatalogoError(
                code="CXCREC_006",
                message="El id de factura (DocumentoCxc) no existe en cartera.",
                solution=(
                    "Use el campo factura con el id devuelto por facturas-con-saldo, "
                    "o documento con el id de inm_documento."
                ),
                field="factura",
            )

        doc_id = row.get("documento")
        if doc_id not in (None, ""):
            raw = int(doc_id)
            cxc = DocumentoCxc.objects.filter(id=raw).only("documento_id").first()
            if Documento.objects.filter(pk=raw).exists():
                # Ambigüedad posible: el id puede venir de facturas-con-saldo (DocumentoCxc.id)
                # y coincidir con un id existente en inm_documento de otra factura.
                # Si el registro CxC apunta a otro documento de inventario, se prioriza CxC.
                if cxc and int(cxc.documento_id) != raw:
                    return int(cxc.documento_id)
                return raw
            if cxc:
                return int(cxc.documento_id)
            raise CxcCatalogoError(
                code="CXCREC_006",
                message="El documento no existe en inventario ni en cartera CxC.",
                solution=(
                    "Envíe documento=id de inm_documento, o el mismo id que devuelve "
                    "facturas-con-saldo (registro DocumentoCxc); también puede usar "
                    "factura=<id DocumentoCxc>."
                ),
                field="documento",
            )

        raise CxcCatalogoError(
            code="CXCREC_006",
            message="documento o factura es requerido en facturas_pagadas.",
            solution=(
                "Incluya documento (id inm_documento o id DocumentoCxc de la lista) "
                "o factura (id DocumentoCxc)."
            ),
            field="documento",
        )

    def _parse_detalles_facturas(self, raw: Any) -> List[DetalleFacturaDTO]:
        if raw in (None, ""):
            return []
        if not isinstance(raw, list):
            raise CxcCatalogoError(
                code="CXCREC_006",
                message="facturas_pagadas debe ser una lista.",
                solution="Envíe los detalles de facturas en una lista.",
                field="facturas_pagadas",
            )
        out: List[DetalleFacturaDTO] = []
        for row in raw:
            documento_id = self._resolver_documento_id_desde_fila(row)
            out.append(
                DetalleFacturaDTO(
                    documento_id=documento_id,
                    valor_pagado=self._to_decimal_non_negative(
                        row.get("valor_pagado", 0), "valor_pagado"
                    ),
                    valor_descuento=self._to_decimal_non_negative(
                        row.get("valor_descuento", 0), "valor_descuento"
                    ),
                    valor_retefuente=self._to_decimal_non_negative(
                        row.get("valor_retefuente", 0), "valor_retefuente"
                    ),
                    valor_reteica=self._to_decimal_non_negative(
                        row.get("valor_reteica", 0), "valor_reteica"
                    ),
                    ajuste_al_peso=self._to_decimal_non_negative(
                        row.get("ajuste_al_peso", 0), "ajuste_al_peso"
                    ),
                )
            )
        return out

    def _saldo_cartera_cliente(self, tercero_id: int) -> Decimal:
        qs = DocumentoCxc.objects.filter(
            q_documento_pertenece_tercero_cxc(tercero_id),
            documento__anulado=False,
            saldo__gt=0,
        )
        total = Decimal("0")
        for x in qs.only("saldo"):
            total += x.saldo
        return total

    def _obtener_recibo(self, recibo_id: int) -> ReciboCaja:
        recibo = ReciboCaja.objects.filter(id=recibo_id).first()
        if not recibo:
            raise CxcCatalogoError(
                code="CXCREC_003",
                message="Recibo no existe.",
                solution="Verifique el recibo solicitado.",
                field="recibo",
                status_code=404,
            )
        return recibo

    @staticmethod
    def _modelo_consecutivo(tipo_documento: str):
        return (
            ConsecutivoNotaCreditoCxc
            if tipo_documento == TIPO_DOC_NOTA_CREDITO
            else ConsecutivoReciboCxc
        )

    def _tomar_siguiente_numero(
        self,
        tipo_documento: str,
        bodega_id: int,
        numero_solicitado: int | None = None,
    ) -> int:
        modelo = self._modelo_consecutivo(tipo_documento)
        consecutivo, _ = modelo.objects.select_for_update().get_or_create(
            bodega_id=bodega_id,
            defaults={"consecutivo": 0},
        )
        if numero_solicitado is not None:
            n = int(numero_solicitado)
            if n < 1:
                raise CxcCatalogoError(
                    code="CXCREC_006",
                    message="El número de documento debe ser un entero mayor o igual a 1.",
                    solution="Indique un número válido o deje el sugerido.",
                    field="numero",
                )
            if ReciboCaja.objects.filter(
                bodega_id=bodega_id,
                tipo_documento_recibo=tipo_documento,
                numero_recibo=n,
            ).exists():
                raise CxcCatalogoError(
                    code="CXCREC_006",
                    message=(
                        f"Ya existe un documento con el consecutivo {n} "
                        "para esta bodega y tipo."
                    ),
                    solution="Use otro número o deje el sugerido por el sistema.",
                    field="numero",
                )
            if n > int(consecutivo.consecutivo):
                consecutivo.consecutivo = n
                consecutivo.save(update_fields=["consecutivo", "updated_at"])
            return n

        qs = ReciboCaja.objects.filter(
            bodega_id=bodega_id,
            tipo_documento_recibo=tipo_documento,
        )
        max_usado = max_numero_serie(qs, "numero_recibo")
        n = siguiente_consecutivo_max_mas_uno(max_usado, int(consecutivo.consecutivo))
        if n > int(consecutivo.consecutivo):
            consecutivo.consecutivo = n
            consecutivo.save(update_fields=["consecutivo", "updated_at"])
        return n

    def _decrementar_consecutivo_si_es_ultimo(
        self,
        tipo_documento: str,
        bodega_id: int,
        numero_recibo: int,
    ) -> None:
        modelo = self._modelo_consecutivo(tipo_documento)
        fila = modelo.objects.select_for_update().filter(bodega_id=bodega_id).first()
        if not fila:
            return
        nuevo = consecutivo_tras_eliminar_ultimo(
            int(fila.consecutivo), int(numero_recibo)
        )
        if nuevo is not None:
            fila.consecutivo = nuevo
            fila.save(update_fields=["consecutivo", "updated_at"])

    @staticmethod
    def _numero_solicitado_desde_payload(payload: Dict[str, Any]) -> int | None:
        raw = payload.get("numero", payload.get("numero_recibo"))
        if raw in (None, ""):
            return None
        try:
            return int(raw)
        except (TypeError, ValueError) as exc:
            raise CxcCatalogoError(
                code="CXCREC_006",
                message="El número de documento no es válido.",
                solution="Envíe un entero positivo o omita el campo.",
                field="numero",
            ) from exc

    def obtener_numero_sugerido(
        self, user, *, tipo_documento: str, bodega_id: int
    ) -> int:
        """
        Peek del siguiente número (no incrementa; informativo para el alta).
        """
        self._validate_permission(user, "add")
        tipo = str(tipo_documento or "").strip().lower()
        if tipo not in TIPOS_DOC_VALIDOS:
            raise CxcCatalogoError(
                code="CXCREC_006",
                message="El tipo de documento no es válido.",
                solution="Envíe tipo_documento=recibo|nota_credito|nota_debito.",
                field="tipo_documento",
            )
        if bodega_id in (None, ""):
            raise CxcCatalogoError(
                code="CXCREC_006",
                message="El campo bodega es requerido.",
                solution="Envíe un id de bodega válido.",
                field="bodega",
            )
        qs = ReciboCaja.objects.filter(
            bodega_id=int(bodega_id),
            tipo_documento_recibo=tipo,
        )
        max_usado = max_numero_serie(qs, "numero_recibo")
        modelo = self._modelo_consecutivo(tipo)
        fila = (
            modelo.objects.filter(bodega_id=int(bodega_id)).only("consecutivo").first()
        )
        almacenado = int(fila.consecutivo) if fila is not None else 0
        return siguiente_consecutivo_max_mas_uno(max_usado, almacenado)

    def _validate_create_recibo_required_fields(self, payload: Dict[str, Any]) -> None:
        required = [
            "tipo_documento",
            "bodega",
            "fecha",
            "tercero",
        ]
        for field in required:
            if payload.get(field) in (None, ""):
                raise CxcCatalogoError(
                    code="CXCREC_006",
                    message=f"El campo {field} es requerido.",
                    solution=f"Envíe un valor válido para {field}.",
                    field=field,
                )
        tipo = str(payload.get("tipo_documento") or "").strip().lower()
        if tipo == TIPO_DOC_RECIBO:
            vc = payload.get("valor_cuenta_bancaria")
            if vc in (None, "") or not isinstance(vc, list) or len(vc) == 0:
                raise CxcCatalogoError(
                    code="CXCREC_006",
                    message="El campo valor_cuenta_bancaria es requerido.",
                    solution="Envíe al menos una cuenta bancaria con valor.",
                    field="valor_cuenta_bancaria",
                )

    def _validate_update_recibo_required_fields(
        self, payload: Dict[str, Any], tipo_documento_recibo: str
    ) -> None:
        editables = {
            "fecha",
            "tercero",
            "descripcion",
            "facturas_pagadas",
            "valor_cuenta_bancaria",
            "valor_anticipo_aplicado",
            "ajuste_al_peso",
        }
        if not any(k in payload for k in editables):
            raise CxcCatalogoError(
                code="CXCREC_006",
                message="No se enviaron datos para modificar el recibo.",
                solution="Envíe al menos un campo editable del recibo.",
                field="recibo",
            )
        if (
            tipo_documento_recibo == TIPO_DOC_RECIBO
            and "valor_cuenta_bancaria" in payload
            and payload.get("valor_cuenta_bancaria") in (None, "")
        ):
            raise CxcCatalogoError(
                code="CXCREC_006",
                message="El campo valor_cuenta_bancaria es requerido.",
                solution="Envíe al menos una cuenta bancaria con valor.",
                field="valor_cuenta_bancaria",
            )

    def _validate_emails_requeridos(self, payload: Dict[str, Any]) -> List[str]:
        emails = payload.get("emails")
        if not isinstance(emails, list) or not emails:
            raise CxcCatalogoError(
                code="CXCREC_006",
                message="El campo emails es requerido.",
                solution="Envíe al menos un correo válido.",
                field="emails",
            )
        out: List[str] = []
        for email in emails:
            if not isinstance(email, str) or not email.strip():
                raise CxcCatalogoError(
                    code="CXCREC_006",
                    message="El campo emails contiene un valor inválido.",
                    solution="Use solo correos electrónicos válidos.",
                    field="emails",
                )
            correo = email.strip()
            try:
                validate_email(correo)
            except ValidationError as exc:
                raise CxcCatalogoError(
                    code="CXCREC_006",
                    message="El campo emails contiene un valor inválido.",
                    solution="Use solo correos electrónicos válidos.",
                    field="emails",
                ) from exc
            out.append(correo)
        return out

    def _generar_pdf_recibo_bytes(self, request, recibo_id: int) -> bytes:
        columnas = ReciboCaja.obtener_columnas_exportar()
        resp = exportar_generico(
            request=request,
            formato=ExportarFormato.PDF,
            modelo=ReciboCaja,
            columnas=columnas,
            order_by="numero",
            id=recibo_id,
        )
        if not hasattr(resp, "streaming_content"):
            raise CxcCatalogoError(
                code="CXCREC_006",
                message="No fue posible generar la impresión del recibo.",
                solution="Verifique los datos del recibo e intente nuevamente.",
                field="recibo",
                status_code=500,
            )
        try:
            return b"".join(resp.streaming_content)
        finally:
            if hasattr(resp, "close"):
                resp.close()

    def _contexto_pdf_recibo(self, request, recibo: ReciboCaja) -> Dict[str, Any]:
        cuentas = list(recibo.cuentas_bancarias.all())
        facturas = list(recibo.facturas_pagadas.all())
        total_recibido = sum((x.valor_recibido for x in cuentas), Decimal("0"))
        total_pagado = sum((x.valor_pagado for x in facturas), Decimal("0"))
        total_descuento = sum((x.valor_descuento for x in facturas), Decimal("0"))
        total_retefuente = sum((x.valor_retefuente for x in facturas), Decimal("0"))
        total_reteica = sum((x.valor_reteica for x in facturas), Decimal("0"))
        total_aplicado = total_pagado - (
            total_descuento + total_retefuente + total_reteica
        )
        numero = f"{recibo.bodega.prefijo}-{recibo.numero_recibo}"

        facturas_ctx = []
        for d in facturas:
            documento = d.documento
            doc_cxc = getattr(documento, "cxc_documento", None)
            referencia_importacion = extraer_referencia_importacion(
                documento.documento_externo
            )
            valor_factura = Decimal("0")
            saldo_pendiente = Decimal("0")
            if doc_cxc is not None:
                valor_factura = (
                    doc_cxc.valor_factura or doc_cxc.valor_notas_debito or Decimal("0")
                )
                saldo_pendiente = doc_cxc.saldo or Decimal("0")
            facturas_ctx.append(
                {
                    "prefijo": "" if referencia_importacion else documento.prefijo,
                    "numero": referencia_importacion or documento.numero_documento,
                    "referencia_importacion": referencia_importacion,
                    "valor_factura": valor_factura,
                    "saldo_pendiente": saldo_pendiente,
                    "valor_pagado": d.valor_pagado,
                    "valor_descuento": d.valor_descuento,
                    "valor_retefuente": d.valor_retefuente,
                    "valor_reteica": d.valor_reteica,
                    "ajuste_al_peso": d.ajuste_al_peso,
                }
            )

        cuentas_ctx = []
        for c in cuentas:
            cuenta = c.cuenta_bancaria_caja
            if cuenta is not None:
                banco = getattr(cuenta.banco_caja, "descripcion", "") or ""
                numero_cuenta = getattr(cuenta, "numero_cuenta", "") or ""
            else:
                forma = c.forma_pago
                banco = getattr(forma, "descripcion", "") or "—"
                numero_cuenta = "—"
            cuentas_ctx.append(
                {
                    "banco": banco,
                    "numero_cuenta": numero_cuenta,
                    "valor_recibido": c.valor_recibido,
                }
            )

        total_valor_factura = sum(
            (f["valor_factura"] for f in facturas_ctx), Decimal("0")
        )
        total_saldo_pendiente_facturas = sum(
            (f["saldo_pendiente"] for f in facturas_ctx), Decimal("0")
        )

        return {
            "empresa": DocumentoImpresionService.get_datos_empresa(request),
            "logo_base64": DocumentoImpresionService.get_logo(request),
            "fecha_generacion": timezone.localtime(timezone.now()),
            "recibo": recibo,
            "titulo_documento_pdf": {
                TIPO_DOC_RECIBO: "Recibo de caja",
                TIPO_DOC_NOTA_CREDITO: "Nota crédito",
                TIPO_DOC_NOTA_DEBITO: "Nota débito",
            }.get(recibo.tipo_documento_recibo, "Recibo de caja"),
            "numero_visible": numero,
            "tercero_nit": getattr(recibo.tercero, "identificacion", ""),
            "tercero_desc": getattr(recibo.tercero, "descripcion", ""),
            "cuentas": cuentas_ctx,
            "facturas": facturas_ctx,
            "totales": {
                "recibido": total_recibido,
                "anticipo_aplicado": recibo.valor_anticipo_aplicado,
                "pagado": total_pagado,
                "descuento": total_descuento,
                "retefuente": total_retefuente,
                "reteica": total_reteica,
                "aplicado": total_aplicado,
                "excedente": recibo.valor_excedente,
                "valor_factura": total_valor_factura,
                "saldo_pendiente": total_saldo_pendiente_facturas,
            },
        }

    def _generar_pdf_recibo_formato_carta_bytes(
        self, request, recibo: ReciboCaja
    ) -> bytes:
        try:
            contexto = self._contexto_pdf_recibo(request, recibo)
            html = render_to_string(
                "pdf_templates/recibo_cxc_formato_carta.html", contexto
            )
            return HTML(string=html).write_pdf()
        except Exception as exc:  # noqa: BLE001
            logger.exception(
                "Error al generar PDF del recibo de caja CxC.",
                extra={"recibo_id": getattr(recibo, "pk", None)},
            )
            raise CxcCatalogoError(
                code="CXCREC_500",
                message="No fue posible generar el PDF del recibo de caja.",
                solution=(
                    "Verifique la plantilla del recibo y la configuración de generación del PDF, "
                    "y vuelva a intentarlo."
                ),
                field="pdf",
                status_code=500,
            ) from exc

    def imprimir_recibo(self, user, request, recibo_id: int) -> FileResponse:
        self._validate_permission(user, "view")
        recibo = self._obtener_recibo(recibo_id)
        recibo = (
            ReciboCaja.objects.select_related("bodega", "tercero", "usuario")
            .prefetch_related(
                "cuentas_bancarias__cuenta_bancaria_caja__banco_caja",
                "cuentas_bancarias__forma_pago",
                "facturas_pagadas__documento__cxc_documento",
            )
            .get(pk=recibo.pk)
        )
        contexto = self._contexto_pdf_recibo(request, recibo)
        pdf_bytes = self._generar_pdf_recibo_formato_carta_bytes(request, recibo)
        response = FileResponse(BytesIO(pdf_bytes), content_type="application/pdf")
        response["Content-Disposition"] = (
            f'inline; filename="recibo_{contexto["numero_visible"]}.pdf"'
        )
        return response

    def _parse_create_recibo_payload(
        self, payload: Dict[str, Any]
    ) -> _ParsedCreateRecibo:
        tipo_documento = self._validate_tipo_documento(payload.get("tipo_documento"))
        bodega = self._validate_bodega(payload.get("bodega"))
        fecha = self._validate_fecha(payload.get("fecha"))
        tercero = self._validate_tercero(payload.get("tercero"))
        descripcion = str(payload.get("descripcion") or "").strip()
        cuentas = self._parse_detalles_cuentas(
            payload.get("valor_cuenta_bancaria"),
            requerido=tipo_documento == TIPO_DOC_RECIBO,
        )
        facturas = self._parse_detalles_facturas(payload.get("facturas_pagadas"))
        return _ParsedCreateRecibo(
            tipo_documento=tipo_documento,
            bodega=bodega,
            fecha=fecha,
            tercero=tercero,
            descripcion=descripcion,
            cuentas=cuentas,
            facturas=facturas,
        )

    def _sum_total_recibido(self, cuentas: List[DetalleCuentaDTO]) -> Decimal:
        return sum((x.valor_recibido for x in cuentas), Decimal("0"))

    def _sum_total_recibido_desde_recibo(self, recibo: ReciboCaja) -> Decimal:
        total = Decimal("0")
        for v in ReciboCuentaBancaria.objects.filter(recibo_caja=recibo).values_list(
            "valor_recibido", flat=True
        ):
            total += v
        return total

    def _sum_total_aplicado_desde_recibo(self, recibo: ReciboCaja) -> Decimal:
        total = Decimal("0")
        for item in recibo.facturas_pagadas.only(
            "valor_pagado",
            "valor_descuento",
            "valor_retefuente",
            "valor_reteica",
        ):
            total += item.valor_pagado - (
                item.valor_descuento + item.valor_retefuente + item.valor_reteica
            )
        return total

    def _calc_valor_excedente(
        self, tipo_documento: str, total_recibido: Decimal, total_aplicado: Decimal
    ) -> Decimal:
        if tipo_documento == TIPO_DOC_RECIBO:
            return total_recibido - total_aplicado
        if total_recibido <= 0:
            return Decimal("0")
        diff = total_recibido - total_aplicado
        return diff if diff > 0 else Decimal("0")

    def _max_ajuste_al_peso(self) -> Decimal:
        """
        Tope configurado para absorber diferencias de pago en ajuste al peso.
        """
        return ConfiguracionCxcService.get_ajuste_al_peso()

    def _resolver_excedente_y_ajuste(
        self,
        tipo_documento: str,
        total_recibido: Decimal,
        total_aplicado: Decimal,
        anticipo_disponible: Decimal = Decimal("0"),
    ) -> tuple[Decimal, Decimal]:
        """Retorna (valor_excedente, ajuste_al_peso_aplicado) según configuración.

        Regla:
        - Si falta dinero en bancos, primero se cubre con ``anticipo_disponible``.
          El remanente se intenta absorber con ajuste al peso o, si excede el tope,
          se lanza error.
        - Si sobra dinero en bancos, dentro del ajuste se registra como ajuste; por
          encima queda como excedente (anticipo nuevo para el tercero).
        - El anticipo NUNCA genera excedente por sí solo: lo que no se consuma queda
          en su propia tabla (``cce_saldo_anticipo_tercero``) y no toca a bancos.
        """
        diff = total_recibido - total_aplicado
        ajuste_max = self._max_ajuste_al_peso()

        if tipo_documento == TIPO_DOC_RECIBO:
            if diff < 0:
                faltante = abs(diff)
                # El anticipo aplicado consume primero el faltante en bancos.
                faltante_tras_anticipo = max(
                    Decimal("0"), faltante - anticipo_disponible
                )
                if faltante_tras_anticipo == 0:
                    return Decimal("0"), Decimal("0")
                if faltante_tras_anticipo <= ajuste_max:
                    return Decimal("0"), faltante_tras_anticipo
                raise CxcCatalogoError(
                    code="CXCREC_006",
                    message="No se puede pagar más del valor recibido.",
                    solution=(
                        "Ajuste los pagos, incremente el valor recibido o configure un ajuste al peso mayor."
                    ),
                    field="valor_cuenta_bancaria",
                )
            if diff > 0 and diff <= ajuste_max:
                return Decimal("0"), diff
            return diff, Decimal("0")

        # Nota crédito (sin cuentas bancarias normalmente)
        if total_recibido > 0 and total_recibido < total_aplicado:
            faltante = total_aplicado - total_recibido
            faltante_tras_anticipo = max(Decimal("0"), faltante - anticipo_disponible)
            if faltante_tras_anticipo == 0:
                return Decimal("0"), Decimal("0")
            if faltante_tras_anticipo <= ajuste_max:
                return Decimal("0"), faltante_tras_anticipo
            raise CxcCatalogoError(
                code="CXCREC_006",
                message="No se puede aplicar más del valor registrado en cuentas bancarias.",
                solution="Ajuste las facturas o incremente el valor en cuentas.",
                field="valor_cuenta_bancaria",
            )

        excedente = self._calc_valor_excedente(
            tipo_documento, total_recibido, total_aplicado
        )
        if excedente > 0 and excedente <= ajuste_max:
            return Decimal("0"), excedente
        return excedente, Decimal("0")

    def _resolver_ajuste_final(
        self, ajuste_payload: Decimal, ajuste_auto: Decimal
    ) -> Decimal:
        # El ajuste funcional se deriva de los totales del recibo.
        # Si el front envía un valor distinto, no se bloquea la operación:
        # se prioriza el cálculo automático para mantener consistencia contable.
        _ = ajuste_payload
        return ajuste_auto

    def _ajuste_micro_linea_por_faltante(
        self, saldo_factura: Decimal, valor_pagado_declarado: Decimal
    ) -> Decimal:
        """Diferencia saldo vs valor pagado absorbible hasta el tope global (caso falta
        / H-012).

        No se usa el ``ajuste_al_peso`` por fila del JSON (suele ir en cero): el tope es
        el de configuración CxC, igual que en la cabecera.
        """
        faltante = max(Decimal("0"), saldo_factura - valor_pagado_declarado)
        tope = self._max_ajuste_al_peso()
        if 0 < faltante <= tope:
            return faltante
        return Decimal("0")

    def _validate_totales_cuentas_vs_aplicado(
        self,
        tipo_documento: str,
        total_recibido: Decimal,
        total_aplicado: Decimal,
        anticipo_disponible: Decimal = Decimal("0"),
    ) -> None:
        self._resolver_excedente_y_ajuste(
            tipo_documento, total_recibido, total_aplicado, anticipo_disponible
        )

    def _saldo_anticipo_disponible(
        self, tercero_id: int, fecha: date, excluir_recibo_id: int | None = None
    ) -> Decimal:
        """Saldo de anticipo disponible del tercero en el periodo (anio, mes) de la
        fecha.

        Si se edita un recibo, el anticipo previamente aplicado por ese mismo recibo se
        considera "liberado" y se suma al disponible.
        """
        saldo = (
            SaldoAnticipoTercero.objects.filter(
                tercero_id=tercero_id, anio=fecha.year, mes=fecha.month
            )
            .values_list("saldo", flat=True)
            .first()
        )
        disponible = Decimal(saldo) if saldo is not None else Decimal("0")
        if excluir_recibo_id:
            previo = (
                ReciboCaja.objects.filter(id=excluir_recibo_id)
                .values_list("valor_anticipo_aplicado", flat=True)
                .first()
            )
            if previo:
                disponible += Decimal(previo)
        return disponible

    def _validate_anticipo_contra_saldo(
        self,
        tercero_id: int,
        fecha: date,
        valor_anticipo: Decimal,
        excluir_recibo_id: int | None = None,
    ) -> None:
        if valor_anticipo <= 0:
            return
        disponible = self._saldo_anticipo_disponible(
            tercero_id, fecha, excluir_recibo_id=excluir_recibo_id
        )
        if valor_anticipo > disponible:
            raise CxcCatalogoError(
                code="CXCREC_007",
                message=(
                    f"El anticipo aplicado ({formato_colombiano(valor_anticipo, 0)}) supera "
                    f"el saldo disponible del tercero ({formato_colombiano(disponible, 0)})."
                ),
                solution=(
                    "Reduzca el valor del anticipo o verifique el saldo disponible "
                    "del cliente en la fecha del recibo."
                ),
                field="valor_anticipo_aplicado",
            )

    def _validate_facturas_y_calcular_total_aplicado(
        self,
        facturas: List[DetalleFacturaDTO],
        tercero_id: int,
        fecha_ref: date,
        excluir_recibo_id: int | None = None,
    ) -> Decimal:
        total_aplicado = Decimal("0")
        vistos: set[int] = set()
        for f in facturas:
            if f.documento_id in vistos:
                raise CxcCatalogoError(
                    code="CXCREC_006",
                    message="Documento duplicado en facturas_pagadas.",
                    solution="No repita el mismo documento en el mismo recibo.",
                    field="documento",
                )
            vistos.add(f.documento_id)

            documento = (
                Documento.objects.select_for_update().filter(id=f.documento_id).first()
            )
            if not documento or documento.anulado:
                raise CxcCatalogoError(
                    code="CXCREC_006",
                    message="El documento no es válido para pago.",
                    solution="Use documentos en cartera vigentes y con saldo.",
                    field="documento",
                )
            if tercero_id_cxc_desde_documento(documento) != tercero_id:
                raise CxcCatalogoError(
                    code="CXCREC_006",
                    message="La factura no pertenece al tercero del recibo.",
                    solution="Use solo facturas del mismo tercero del encabezado.",
                    field="documento",
                )
            factura_cxc = (
                DocumentoCxc.objects.select_for_update()
                .filter(documento_id=f.documento_id)
                .first()
            )
            if not factura_cxc:
                raise CxcCatalogoError(
                    code="CXCREC_006",
                    message="El documento no está registrado en cartera CxC.",
                    solution=(
                        "Verifique que la factura exista en CxC (documento correcto). "
                        "Si usa el id de facturas-con-saldo, puede enviarlo en "
                        "`factura` o como `documento` si no hay otro documento de inventario "
                        "con el mismo número."
                    ),
                    field="documento",
                )
            saldo_corte = saldo_cxc_a_fecha(f.documento_id, fecha_ref)
            saldo_cabecera = Decimal(factura_cxc.saldo)
            saldo_validacion = (
                saldo_corte if saldo_corte is not None else saldo_cabecera
            )
            if saldo_corte is not None and saldo_cabecera < saldo_corte:
                factura_cxc.saldo = saldo_corte
                factura_cxc.save(update_fields=["saldo", "updated_at"])
            if excluir_recibo_id:
                # En edición, el saldo actual ya descuenta lo aplicado por este mismo recibo.
                # Para validar "reemplazo" de líneas, se suma de vuelta lo propio del recibo.
                previo_mismo_recibo = (
                    ReciboFacturaPagada.objects.filter(
                        recibo_caja_id=excluir_recibo_id,
                        documento_id=f.documento_id,
                    )
                    .values_list("valor_pagado", flat=True)
                    .first()
                )
                if previo_mismo_recibo:
                    saldo_validacion += Decimal(previo_mismo_recibo)
            if saldo_validacion <= 0:
                raise CxcCatalogoError(
                    code="CXCREC_006",
                    message="La factura no tiene saldo pendiente.",
                    solution="Use documentos con saldo mayor a cero en cartera CxC.",
                    field="documento",
                )
            tope_ajuste = self._max_ajuste_al_peso()
            limite_declarado = saldo_validacion + tope_ajuste
            if f.valor_pagado > limite_declarado:
                numero = f"{documento.prefijo}-{documento.numero_documento}"
                raise CxcCatalogoError(
                    code="CXCREC_006",
                    message=(
                        f"El valor pagado {formato_colombiano(f.valor_pagado, 0)} supera el saldo "
                        f"de la factura {numero} más el ajuste al peso permitido "
                        f"({formato_colombiano(tope_ajuste, 0)}); el máximo declarable es "
                        f"{formato_colombiano(limite_declarado, 0)}."
                    ),
                    solution=_(
                        "Aplique a la factura como máximo su saldo pendiente (más el "
                        "ajuste al peso permitido en CxC). Si el abono en el extracto "
                        "es mayor, cree el recibo manual en cartera para aplicar el "
                        "excedente o a otras facturas."
                    ),
                    field="valor_pagado",
                )
            total_descuentos_y_retenciones = (
                f.valor_descuento + f.valor_retefuente + f.valor_reteica
            )
            if total_descuentos_y_retenciones >= f.valor_pagado:
                numero = f"{documento.prefijo}-{documento.numero_documento}"
                raise CxcCatalogoError(
                    code="CXCREC_006",
                    message=(
                        "La suma de descuento, retefuente y reteica no puede ser "
                        f"mayor o igual al valor pagado en la factura {numero}."
                    ),
                    solution=(
                        "Ajuste los valores para que (descuento + retefuente + reteica) "
                        "sea menor que valor_pagado."
                    ),
                    field="valor_pagado",
                )
            total_aplicado += f.valor_pagado - total_descuentos_y_retenciones
        return total_aplicado

    def _validate_total_recibido_vs_aplicado(
        self, total_recibido: Decimal, total_aplicado: Decimal
    ) -> None:
        self._resolver_excedente_y_ajuste(
            TIPO_DOC_RECIBO, total_recibido, total_aplicado
        )

    def _persist_recibo_nuevo(
        self,
        user,
        payload: Dict[str, Any],
        parsed: _ParsedCreateRecibo,
        total_recibido: Decimal,
        total_aplicado: Decimal,
    ) -> ReciboCaja:
        numero = self._tomar_siguiente_numero(
            parsed.tipo_documento,
            parsed.bodega.id,
            self._numero_solicitado_desde_payload(payload),
        )
        saldo_cartera = self._saldo_cartera_cliente(parsed.tercero.id)
        valor_anticipo = self._to_decimal_non_negative(
            payload.get("valor_anticipo_aplicado", 0),
            "valor_anticipo_aplicado",
        )
        valor_excedente, ajuste_auto = self._resolver_excedente_y_ajuste(
            parsed.tipo_documento,
            total_recibido,
            total_aplicado,
            anticipo_disponible=valor_anticipo,
        )
        ajuste_payload = self._to_decimal_non_negative(
            payload.get("ajuste_al_peso", 0),
            "ajuste_al_peso",
        )
        ajuste_final = self._resolver_ajuste_final(ajuste_payload, ajuste_auto)

        line_specs: list[tuple[DetalleFacturaDTO, Decimal, Decimal, Decimal]] = []
        sum_ajuste_faltante_lineas = Decimal("0")
        for row in parsed.facturas:
            factura_cxc = (
                DocumentoCxc.objects.filter(documento_id=row.documento_id)
                .only("saldo")
                .first()
            )
            saldo_factura = Decimal(factura_cxc.saldo) if factura_cxc else Decimal("0")
            ajuste_faltante = self._ajuste_micro_linea_por_faltante(
                saldo_factura, row.valor_pagado
            )
            sobre_declarado = max(Decimal("0"), row.valor_pagado - saldo_factura)
            sum_ajuste_faltante_lineas += ajuste_faltante + sobre_declarado
            line_specs.append((row, ajuste_faltante, sobre_declarado, saldo_factura))

        ajuste_cabecera = max(ajuste_final, sum_ajuste_faltante_lineas)
        remanente_en_linea = max(
            Decimal("0"), ajuste_cabecera - sum_ajuste_faltante_lineas
        )
        # Solo imputar remanente en la línea cuando sobra dinero en caja frente al aplicado;
        # si falta efectivo pero el ajuste va por cabecera (valor_pagado = saldo), la línea
        # queda solo con el micro faltante saldo vs valor_pagado.
        if total_recibido <= total_aplicado:
            remanente_en_linea = Decimal("0")

        try:
            recibo = ReciboCaja.objects.create(
                bodega=parsed.bodega,
                tipo_documento_recibo=parsed.tipo_documento,
                numero_recibo=numero,
                fecha=parsed.fecha,
                tercero=parsed.tercero,
                descripcion=parsed.descripcion,
                anulado=False,
                valor_excedente=valor_excedente,
                valor_anticipo_aplicado=valor_anticipo,
                ajuste_al_peso=ajuste_cabecera,
                saldo_cartera=saldo_cartera,
                usuario=user,
            )
        except IntegrityError as exc:
            logger.exception("Error de integridad al crear recibo CxC: %s", exc)
            raise self._translate_create_recibo_integrity_error(
                exc,
                tipo_documento=parsed.tipo_documento,
                bodega_prefijo=getattr(parsed.bodega, "prefijo", None),
                numero_recibo=numero,
            ) from exc

        for row in parsed.cuentas:
            ReciboCuentaBancaria.objects.create(
                recibo_caja=recibo,
                forma_pago_id=row.forma_pago_id,
                cuenta_bancaria_caja_id=row.cuenta_bancaria_caja_id,
                valor_recibido=row.valor_recibido,
            )

        # El anticipo aplicado se registra en la cabecera (valor_anticipo_aplicado)
        # y actúa solo como fuente de fondeo frente al valor recibido en bancos.
        # El `valor_pagado` por factura es exactamente el que el usuario aplicó;
        # no se le debe sumar el anticipo porque el saldo de la factura se reduce
        # por `valor_pagado` vía trigger y duplicaría la afectación.
        for idx, (row, ajuste_faltante, sobre_declarado, saldo_factura) in enumerate(
            line_specs
        ):
            # El trigger aplica ``valor_pagado`` al saldo: no puede exceder el saldo aunque el
            # usuario declare hasta saldo+tope; el exceso declarado va en ``ajuste_al_peso``.
            valor_para_trigger = min(saldo_factura, row.valor_pagado + ajuste_faltante)
            ajuste_linea = (
                ajuste_faltante
                + sobre_declarado
                + (remanente_en_linea if idx == 0 else Decimal("0"))
            )
            ReciboFacturaPagada.objects.create(
                recibo_caja=recibo,
                documento_id=row.documento_id,
                valor_pagado=valor_para_trigger,
                valor_descuento=row.valor_descuento,
                valor_retefuente=row.valor_retefuente,
                valor_reteica=row.valor_reteica,
                ajuste_al_peso=ajuste_linea,
            )

        saldo_cartera_post = self._saldo_cartera_cliente(parsed.tercero.id)
        if saldo_cartera_post != saldo_cartera:
            recibo.saldo_cartera = saldo_cartera_post
            recibo.save(update_fields=["saldo_cartera", "updated_at"])

        return recibo

    def _naturaleza_y_mensaje_recibo_creado(
        self, recibo: ReciboCaja
    ) -> tuple[str, str]:
        """Distingue pago a facturas vs.

        solo caja/anticipo para el mensaje al usuario (H-011).
        """
        if recibo.tipo_documento_recibo != TIPO_DOC_RECIBO:
            return NAT_CXC_OTRO_DOC, MSG_CXC_RECIBO_OTRO_DOC_CREADO
        if not recibo.facturas_pagadas.filter(valor_pagado__gt=0).exists():
            return NAT_CXC_RECIBO_SOLO_EXCEDENTE, MSG_CXC_RECIBO_SOLO_EXCEDENTE
        ex = recibo.valor_excedente or Decimal("0")
        if ex > 0:
            return NAT_CXC_RECIBO_PAGO_EXC, MSG_CXC_RECIBO_PAGO_CON_EXCEDENTE
        return NAT_CXC_RECIBO_PAGO_FACTURAS, MSG_CXC_RECIBO_PAGO_A_FACTURAS

    def _respuesta_recibo_creado(
        self, recibo: ReciboCaja, *, contabilidad=None, erp_pyme=None
    ) -> Dict[str, Any]:
        recibo.refresh_from_db()
        nat, message = self._naturaleza_y_mensaje_recibo_creado(recibo)
        out = ReciboCajaReadSerializer(recibo).data
        out["naturaleza_creacion"] = nat
        if contabilidad is not None:
            out["contabilidad"] = contabilidad
        if erp_pyme is not None:
            out["erp_pyme"] = erp_pyme
        return {"message": message, "data": out}

    @atomic_tenant
    def create_recibo(self, user, payload: Dict[str, Any]) -> Dict[str, Any]:
        self._validate_permission(user, "add")
        self._validate_create_recibo_required_fields(payload)
        parsed = self._parse_create_recibo_payload(payload)
        total_recibido = self._sum_total_recibido(parsed.cuentas)
        total_aplicado = self._validate_facturas_y_calcular_total_aplicado(
            parsed.facturas, parsed.tercero.id, parsed.fecha
        )
        valor_anticipo = self._to_decimal_non_negative(
            payload.get("valor_anticipo_aplicado", 0), "valor_anticipo_aplicado"
        )
        self._validate_anticipo_contra_saldo(
            parsed.tercero.id, parsed.fecha, valor_anticipo
        )
        self._validate_totales_cuentas_vs_aplicado(
            parsed.tipo_documento,
            total_recibido,
            total_aplicado,
            anticipo_disponible=valor_anticipo,
        )
        recibo = self._persist_recibo_nuevo(
            user, payload, parsed, total_recibido, total_aplicado
        )
        contabilidad = ReciboInterfazContabilidadService.encolar_si_aplica(user, recibo)
        from ewoa.contabilidad.services.erp_pyme_envio_service import (
            ErpPymeEnvioService,
        )

        erp_pyme = ErpPymeEnvioService.enviar_recibo_caja_si_aplica(user, recibo)
        return self._respuesta_recibo_creado(
            recibo, contabilidad=contabilidad, erp_pyme=erp_pyme
        )

    @atomic_tenant
    def update_recibo(
        self, user, recibo_id: int, payload: Dict[str, Any]
    ) -> Dict[str, Any]:
        self._validate_permission(user, "change")
        recibo = self._obtener_recibo(recibo_id)
        recibo = ReciboCaja.objects.select_for_update().get(pk=recibo.pk)

        if recibo.anulado:
            raise CxcCatalogoError(
                code="CXCREC_010",
                message="El recibo está anulado, no se puede modificar.",
                solution="Use un recibo activo y no anulado.",
                field="recibo",
            )

        campos_no_editables = {
            "tipo_documento",
            "tipo_documento_recibo",
            "bodega",
            "numero_recibo",
            "numero",
            "anulado",
            "usuario",
        }
        campos_enviados_no_editables = sorted(
            x for x in payload.keys() if x in campos_no_editables
        )
        if campos_enviados_no_editables:
            raise CxcCatalogoError(
                code="CXCREC_006",
                message=(
                    "No puede modificar los campos: "
                    + ", ".join(campos_enviados_no_editables)
                ),
                solution=(
                    "No modifique tipo, bodega, numero, anulado o usuario del recibo."
                ),
                field="recibo",
            )

        self._validate_update_recibo_required_fields(
            payload, recibo.tipo_documento_recibo
        )

        fecha_nueva = (
            self._validate_fecha(payload.get("fecha"))
            if "fecha" in payload
            else recibo.fecha
        )
        tercero_nuevo = (
            self._validate_tercero(payload.get("tercero"))
            if "tercero" in payload
            else recibo.tercero
        )
        descripcion_nueva = (
            str(payload.get("descripcion") or "").strip()
            if "descripcion" in payload
            else recibo.descripcion
        )
        valor_anticipo_nuevo = (
            self._to_decimal_non_negative(
                payload.get("valor_anticipo_aplicado"),
                "valor_anticipo_aplicado",
            )
            if "valor_anticipo_aplicado" in payload
            else recibo.valor_anticipo_aplicado
        )
        self._validate_anticipo_contra_saldo(
            tercero_nuevo.pk,
            fecha_nueva,
            valor_anticipo_nuevo,
            excluir_recibo_id=recibo.pk,
        )

        if "tercero" in payload:
            tiene_facturas_cruzadas = recibo.facturas_pagadas.exclude(
                q_documento_pertenece_tercero_cxc(tercero_nuevo.pk)
            ).exists()
            if tiene_facturas_cruzadas:
                raise CxcCatalogoError(
                    code="CXCREC_006",
                    message="No puede cambiar el tercero: existen facturas de otro tercero.",
                    solution="Mantenga el tercero original o elimine/recree el recibo.",
                    field="tercero",
                )

        actualizar_facturas = "facturas_pagadas" in payload
        facturas = (
            self._parse_detalles_facturas(payload.get("facturas_pagadas"))
            if actualizar_facturas
            else []
        )
        total_aplicado = (
            self._validate_facturas_y_calcular_total_aplicado(
                facturas,
                int(tercero_nuevo.pk),
                fecha_nueva,
                excluir_recibo_id=recibo.pk,
            )
            if actualizar_facturas
            else self._sum_total_aplicado_desde_recibo(recibo)
        )
        cuentas_nuevas = None
        if "valor_cuenta_bancaria" in payload:
            cuentas_nuevas = self._parse_detalles_cuentas(
                payload.get("valor_cuenta_bancaria"),
                requerido=recibo.tipo_documento_recibo == TIPO_DOC_RECIBO,
            )
            total_recibido_estimado = self._sum_total_recibido(cuentas_nuevas)
        else:
            total_recibido_estimado = self._sum_total_recibido_desde_recibo(recibo)

        if actualizar_facturas:
            _, ajuste_auto_estimado = self._resolver_excedente_y_ajuste(
                recibo.tipo_documento_recibo,
                total_recibido_estimado,
                total_aplicado,
                anticipo_disponible=valor_anticipo_nuevo,
            )
            # Reversa con cabecera anterior (fecha/tercero vigentes en BD).
            ReciboFacturaPagada.objects.filter(recibo_caja=recibo).delete()

        # Persistir cabecera antes de recrear detalle para que los triggers de detalle
        # apliquen usando la fecha/tercero correctos.
        recibo.fecha = fecha_nueva
        recibo.tercero = tercero_nuevo
        recibo.descripcion = descripcion_nueva
        recibo.valor_anticipo_aplicado = valor_anticipo_nuevo
        recibo.save(
            update_fields=[
                "fecha",
                "tercero",
                "descripcion",
                "valor_anticipo_aplicado",
                "updated_at",
            ]
        )

        sum_ajuste_faltante_lineas = Decimal("0")
        if actualizar_facturas:
            # Ver comentario en _persist_recibo_nuevo: el anticipo vive en la cabecera
            # como fuente de fondeo y NO debe sumarse al valor_pagado del detalle.
            for row in facturas:
                factura_cxc = (
                    DocumentoCxc.objects.filter(documento_id=row.documento_id)
                    .only("saldo")
                    .first()
                )
                saldo_factura = (
                    Decimal(factura_cxc.saldo) if factura_cxc else Decimal("0")
                )
                ajuste_faltante = self._ajuste_micro_linea_por_faltante(
                    saldo_factura, row.valor_pagado
                )
                sobre_declarado = max(Decimal("0"), row.valor_pagado - saldo_factura)
                sum_ajuste_faltante_lineas += ajuste_faltante + sobre_declarado
                valor_para_trigger = min(
                    saldo_factura, row.valor_pagado + ajuste_faltante
                )
                ajuste_linea = ajuste_faltante + sobre_declarado
                ReciboFacturaPagada.objects.create(
                    recibo_caja=recibo,
                    documento_id=row.documento_id,
                    valor_pagado=valor_para_trigger,
                    valor_descuento=row.valor_descuento,
                    valor_retefuente=row.valor_retefuente,
                    valor_reteica=row.valor_reteica,
                    ajuste_al_peso=ajuste_linea,
                )

        if cuentas_nuevas is not None:
            ReciboCuentaBancaria.objects.filter(recibo_caja=recibo).delete()
            for row in cuentas_nuevas:
                ReciboCuentaBancaria.objects.create(
                    recibo_caja=recibo,
                    forma_pago_id=row.forma_pago_id,
                    cuenta_bancaria_caja_id=row.cuenta_bancaria_caja_id,
                    valor_recibido=row.valor_recibido,
                )

        total_recibido = self._sum_total_recibido_desde_recibo(recibo)
        self._validate_totales_cuentas_vs_aplicado(
            recibo.tipo_documento_recibo,
            total_recibido,
            total_aplicado,
            anticipo_disponible=valor_anticipo_nuevo,
        )
        valor_excedente, ajuste_auto = self._resolver_excedente_y_ajuste(
            recibo.tipo_documento_recibo,
            total_recibido,
            total_aplicado,
            anticipo_disponible=valor_anticipo_nuevo,
        )
        ajuste_payload = (
            self._to_decimal_non_negative(
                payload.get("ajuste_al_peso"), "ajuste_al_peso"
            )
            if "ajuste_al_peso" in payload
            else Decimal("0")
        )
        recibo.valor_excedente = valor_excedente
        base_ajuste = self._resolver_ajuste_final(ajuste_payload, ajuste_auto)
        recibo.ajuste_al_peso = (
            max(base_ajuste, sum_ajuste_faltante_lineas)
            if actualizar_facturas
            else base_ajuste
        )
        rem_linea = max(
            Decimal("0"), recibo.ajuste_al_peso - sum_ajuste_faltante_lineas
        )
        if total_recibido <= total_aplicado:
            rem_linea = Decimal("0")
        if actualizar_facturas and rem_linea > 0:
            primera = recibo.facturas_pagadas.order_by("id").first()
            if primera is not None:
                primera.ajuste_al_peso = primera.ajuste_al_peso + rem_linea
                primera.save(update_fields=["ajuste_al_peso", "updated_at"])
        self._validate_periodo_abierto(recibo.fecha, field="fecha")
        recibo.saldo_cartera = self._saldo_cartera_cliente(recibo.tercero_id)
        recibo.save(
            update_fields=[
                "fecha",
                "tercero",
                "descripcion",
                "valor_anticipo_aplicado",
                "valor_excedente",
                "ajuste_al_peso",
                "saldo_cartera",
                "updated_at",
            ]
        )
        out = ReciboCajaReadSerializer(recibo).data
        return {"message": "Recibo modificado exitosamente", "data": out}

    @atomic_tenant
    def anular_recibo(
        self,
        user,
        recibo_id: int,
        observaciones: str = "",
    ) -> Dict[str, Any]:
        self._validate_permission(user, "change")
        recibo = self._obtener_recibo(recibo_id)
        recibo = ReciboCaja.objects.select_for_update().get(pk=recibo.pk)
        self._validate_periodo_abierto(recibo.fecha, field="fecha")

        if recibo.anulado:
            raise CxcCatalogoError(
                code="CXCREC_010",
                message="El recibo ya se encuentra anulado.",
                solution="Use un recibo activo y no anulado.",
                field="recibo",
            )

        recibo.anulado = True
        observacion = str(observaciones or "").strip()
        detalle = f"{recibo.descripcion} - ANULADO".strip(" -")
        if observacion:
            detalle = f"{detalle}: {observacion}"
        recibo.descripcion = detalle[:255]
        recibo.save(update_fields=["anulado", "descripcion", "updated_at"])
        ReversionInterfazContabilidadService.encolar_si_aplica(
            user,
            origen=ORIGEN_CXC,
            referencia_id=recibo.id,
        )
        out = ReciboCajaReadSerializer(recibo).data
        return {"message": "Recibo anulado exitosamente", "data": out}

    @atomic_tenant
    def delete_recibo(self, user, recibo_id: int) -> Dict[str, Any]:
        self._validate_permission(user, "delete")
        recibo = self._obtener_recibo(recibo_id)
        recibo = ReciboCaja.objects.select_for_update().get(pk=recibo.pk)
        self._validate_periodo_abierto(recibo.fecha, field="fecha")

        data = {
            "id": recibo.id,
            "numero_recibo": recibo.numero_recibo,
            "bodega": recibo.bodega_id,
        }
        numero = recibo.numero_recibo
        tipo_doc = recibo.tipo_documento_recibo
        bodega_id = recibo.bodega_id
        ReversionInterfazContabilidadService.revertir_recibo_cxc_al_eliminar(
            user, recibo.id
        )
        recibo.delete()
        self._decrementar_consecutivo_si_es_ultimo(tipo_doc, bodega_id, numero)
        return {"message": "Recibo eliminado exitosamente", "data": data}

    @atomic_tenant
    def enviar_recibo_por_email(
        self, user, recibo_id: int, request, payload: Dict[str, Any]
    ) -> Dict[str, Any]:
        self._validate_permission(user, "view")
        recibo = self._obtener_recibo(recibo_id)
        recibo = (
            ReciboCaja.objects.select_related("bodega", "tercero", "usuario")
            .prefetch_related(
                "cuentas_bancarias__cuenta_bancaria_caja__banco_caja",
                "cuentas_bancarias__forma_pago",
                "facturas_pagadas__documento__cxc_documento",
            )
            .get(pk=recibo.pk)
        )
        emails = self._validate_emails_requeridos(payload)

        tercero_nombre = (
            recibo.tercero.nombre_persona_o_empresa
            if getattr(recibo, "tercero", None)
            else "Cliente"
        )
        pdf_bytes = self._generar_pdf_recibo_formato_carta_bytes(request, recibo)
        empresa = getattr(user, "empresa", None)
        empresa_nombre = getattr(empresa, "razon_social", "Empresa")
        empresa_correo = getattr(empresa, "email", "N/A")
        asunto = f"{empresa_nombre}: Recibo de caja #{recibo.numero}"
        cuerpo = (
            "Cordial saludo.\n\n"
            "Adjunto a este correo encontrará el recibo de caja correspondiente al pago realizado.\n\n"
            "Agradecemos su atención y quedamos atentos a cualquier inquietud o requerimiento adicional.\n\n"
            "Nota: Este correo electrónico fue enviado desde una dirección de solo envío. "
            "Las respuestas a este mensaje no serán leídas."
        )
        nombre_archivo = f"recibo_caja_{recibo.numero}.pdf"

        empresa_obj = getattr(user, "empresa", None)
        empresa_id = empresa_obj.id if empresa_obj else 0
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
            raise CxcCatalogoError(
                code=err.get("code", "CXCREC_007"),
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
                # Envío individual para preservar privacidad entre destinatarios (equivalente funcional a CCO).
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
        except Exception as exc:  # noqa: BLE001
            logger.exception("Error al enviar recibo por correo: %s", exc)
            raise CxcCatalogoError(
                code="CXCREC_006",
                message="Error al enviar el correo electrónico.",
                solution="Verifique la configuración de correo e intente nuevamente.",
                field="emails",
                status_code=500,
            ) from exc

        registrar_envio_correo_documento_exitoso(
            origen=OrigenEnvioCorreoDocumentoChoices.CXC,
            referencia_id=recibo.id,
            cantidad_destinatarios=len(emails),
        )

        return {
            "message": "Recibo enviado exitosamente",
            "data": {
                "respuesta": resultado.get("respuesta", "Correo electrónico enviado"),
            },
        }
