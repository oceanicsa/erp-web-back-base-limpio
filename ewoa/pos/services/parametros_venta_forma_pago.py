"""Parámetros y parsing del informe «ventas por forma de pago» (solo PDF carta)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time
from typing import FrozenSet, Optional, Tuple

from django.conf import settings
from django.utils import timezone as django_tz

from ewoa.pos.errors.errores_informe_ventas_forma_pago import (
    InformeVentasFormaPagoValidationError,
)
from ewoa.pos.utils.informe_tipos_documento import tipos_doc_desde_peticion
from ewoa.utils.date_utils import safe_parse_date
from ewoa.utils.request_parsers import parse_bool_param


def _bodega_ids_desde_query(qp) -> Tuple[int, ...]:
    """Una o varias bodegas: ``bodega=1,2`` o ``bodega=1&bodega=2`` o ``bodega_id=…``."""
    ids = _lista_ids_desde_query(qp, "bodega")
    if not ids:
        ids = _lista_ids_desde_query(qp, "bodega_id")
    if not ids:
        raise InformeVentasFormaPagoValidationError(
            mensaje="El valor de bodega es obligatorio.",
            solucion=(
                "Envíe bodega o bodega_id con uno o más ids (ej. bodega=1 o bodega=1,2,3 "
                "o bodega=1&bodega=2)."
            ),
            campo="bodega",
            error_code="POSIFP_006",
        )
    return ids


def _lista_ids_desde_query(qp, nombre: str) -> Tuple[int, ...]:
    valores = qp.getlist(nombre)
    visto: set[int] = set()
    salida: list[int] = []
    for raw in valores:
        for parte in str(raw).split(","):
            parte = parte.strip()
            if not parte:
                continue
            try:
                i = int(parte)
            except (ValueError, TypeError) as exc:
                raise InformeVentasFormaPagoValidationError(
                    mensaje=(
                        f"El valor '{parte}' no es un identificador numérico válido "
                        f"para {nombre}."
                    ),
                    solucion=(
                        f"Envíe {nombre} con uno o más enteros separados por coma "
                        f"o repitiendo el parámetro (p. ej. {nombre}=1, {nombre}=1,2 "
                        f"o {nombre}=1&{nombre}=2)."
                    ),
                    campo=nombre,
                    error_code="POSIFP_010",
                ) from exc
            if i not in visto:
                visto.add(i)
                salida.append(i)
    if valores and not salida:
        raise InformeVentasFormaPagoValidationError(
            mensaje=f"El parámetro {nombre} no contiene ningún id válido.",
            solucion=(
                f"Envíe {nombre} con uno o más enteros separados por coma "
                f"o repitiendo el parámetro (p. ej. {nombre}=1, {nombre}=1,2 "
                f"o {nombre}=1&{nombre}=2)."
            ),
            campo=nombre,
            error_code="POSIFP_011",
        )
    return tuple(salida)


def _parse_hora(txt: Optional[str], campo: str) -> Optional[time]:
    if txt in (None, ""):
        return None
    s = str(txt).strip()
    if not s:
        return None
    partes = s.split(":")
    try:
        h = int(partes[0])
        m = int(partes[1]) if len(partes) > 1 else 0
        sec = int(partes[2]) if len(partes) > 2 else 0
        return time(h, m, sec)
    except (ValueError, IndexError, TypeError) as exc:
        raise InformeVentasFormaPagoValidationError(
            mensaje=f"Hora inválida '{txt}'. Use HH:MM o HH:MM:SS",
            solucion="Envíe una hora con formato HH:MM o HH:MM:SS.",
            campo=campo,
            error_code="POSIFP_008",
        ) from exc


MODO_FORMA_PAGO_TIPO_DOC = "forma_pago_tipo_doc"
MODO_DOCUMENTO = "documento"
MODO_FECHA_FORMA_PAGO = "fecha_forma_pago"
MODO_FORMA_PAGO_RESUMIDO = "forma_pago_resumido"
MODO_TERCERO = "tercero"
MODO_BODEGA_FORMA_TIPO = "bodega_forma_pago_tipo_doc"

MODOS_VALIDOS = frozenset(
    {
        MODO_FORMA_PAGO_TIPO_DOC,
        MODO_DOCUMENTO,
        MODO_FECHA_FORMA_PAGO,
        MODO_FORMA_PAGO_RESUMIDO,
        MODO_TERCERO,
        MODO_BODEGA_FORMA_TIPO,
    }
)

TITULOS_POR_MODO = {
    MODO_FORMA_PAGO_TIPO_DOC: "Forma de pago y tipo de documento",
    MODO_DOCUMENTO: "Documento",
    MODO_FECHA_FORMA_PAGO: "Fecha y Forma de pago",
    MODO_FORMA_PAGO_RESUMIDO: "Resumido por Forma de pago",
    MODO_TERCERO: "Tercero",
    MODO_BODEGA_FORMA_TIPO: "Bodega y Forma de pago y Tipo de documento",
}


def _normalizar_modo(raw: str) -> Optional[str]:
    s = (raw or "").strip().lower()
    if s in MODOS_VALIDOS:
        return s
    alias = {
        # Compatibilidad hacia atrás con notación antigua usando '+'.
        "forma-pago+tipo-doc": MODO_FORMA_PAGO_TIPO_DOC,
        "fecha+forma-pago": MODO_FECHA_FORMA_PAGO,
        "forma-pago+resumido": MODO_FORMA_PAGO_RESUMIDO,
        "bodega+forma-pago+tipo-doc": MODO_BODEGA_FORMA_TIPO,
        "documento": MODO_DOCUMENTO,
        "tercero": MODO_TERCERO,
    }
    return alias.get(s)


@dataclass(frozen=True)
class VentaFormaPagoParametros:
    fecha_inicial: date
    fecha_final: date
    bodega_ids: Tuple[int, ...]
    modo: str
    incluir_nc: bool
    incluir_recibos_pos: bool
    formas_pago: FrozenSet[int]
    tercero_id: Optional[int]
    aplica_filtro_hora: bool
    hora_inicial_aplicada: Optional[time]
    hora_final_aplicada: Optional[time]
    tipos_doc: Optional[tuple[int, ...]] = None

    @property
    def titulo(self) -> str:
        return TITULOS_POR_MODO.get(self.modo, "Ventas por forma de pago")

    @property
    def bodega_id(self) -> int:
        """Primera bodega (compatibilidad con filtros de un solo almacén)."""
        return self.bodega_ids[0]

    @classmethod
    def desde_query(cls, qp) -> VentaFormaPagoParametros:
        fi = qp.get("fecha_inicial") or qp.get("fecha_desde")
        ff = qp.get("fecha_final") or qp.get("fecha_hasta")
        if not fi or str(fi).strip() == "":
            raise InformeVentasFormaPagoValidationError(
                mensaje="El valor de fecha_inicial es obligatorio.",
                solucion="Envíe fecha_inicial (o fecha_desde) en formato YYYY-MM-DD.",
                campo="fecha_inicial",
                error_code="POSIFP_002",
            )
        if not ff or str(ff).strip() == "":
            raise InformeVentasFormaPagoValidationError(
                mensaje="El valor de fecha_final es obligatorio.",
                solucion="Envíe fecha_final (o fecha_hasta) en formato YYYY-MM-DD.",
                campo="fecha_final",
                error_code="POSIFP_003",
            )
        try:
            fecha_inicial = safe_parse_date(str(fi))
            fecha_final = safe_parse_date(str(ff))
        except ValueError as exc:
            raise InformeVentasFormaPagoValidationError(
                mensaje="Las fechas no tienen un formato válido.",
                solucion="Use formato YYYY-MM-DD para fecha_inicial y fecha_final.",
                campo="fecha",
                error_code="POSIFP_004",
            ) from exc
        if fecha_final < fecha_inicial:
            raise InformeVentasFormaPagoValidationError(
                mensaje="El valor de fecha final no puede ser anterior a fecha inicial.",
                solucion="Ajuste el rango para que fecha_inicial <= fecha_final.",
                campo="fecha_final",
                error_code="POSIFP_005",
            )

        bodega_ids = _bodega_ids_desde_query(qp)

        modo_raw = qp.get("modo")
        if modo_raw in (None, "") or str(modo_raw).strip() == "":
            raise InformeVentasFormaPagoValidationError(
                mensaje="El valor de modo es obligatorio.",
                solucion=(
                    "Envíe uno de: forma_pago_tipo_doc, documento, fecha_forma_pago, "
                    "forma_pago_resumido, tercero o bodega_forma_pago_tipo_doc."
                ),
                campo="modo",
                error_code="POSIFP_007",
            )
        modo = _normalizar_modo(str(modo_raw))
        if not modo:
            raise InformeVentasFormaPagoValidationError(
                mensaje=("El valor de modo no es válido."),
                solucion=(
                    "Use: forma_pago_tipo_doc, documento, fecha_forma_pago, "
                    "forma_pago_resumido, tercero o bodega_forma_pago_tipo_doc."
                ),
                campo="modo",
                error_code="POSIFP_007",
            )

        incluir_nc = parse_bool_param(qp, "incluir_nc", default=False)
        incluir_recibos = parse_bool_param(qp, "incluir_recibos_pos", default=False)

        formas = frozenset(_lista_ids_desde_query(qp, "formas_pago"))

        tercero_raw = qp.get("tercero") or qp.get("tercero_id")
        tercero_id: Optional[int] = None
        if tercero_raw not in (None, "") and str(tercero_raw).strip() != "":
            try:
                tercero_id = int(str(tercero_raw).strip())
            except (TypeError, ValueError) as exc:
                raise InformeVentasFormaPagoValidationError(
                    mensaje="El valor de tercero debe ser un identificador numérico válido.",
                    solucion="Envíe un valor entero en tercero o tercero_id.",
                    campo="tercero",
                    error_code="POSIFP_009",
                ) from exc

        hi_raw = qp.get("hora_inicial")
        hf_raw = qp.get("hora_final")
        tiene_hi = hi_raw not in (None, "") and str(hi_raw).strip() != ""
        tiene_hf = hf_raw not in (None, "") and str(hf_raw).strip() != ""

        hora_inicial = _parse_hora(str(hi_raw), "hora_inicial") if tiene_hi else None
        hora_final = _parse_hora(str(hf_raw), "hora_final") if tiene_hf else None

        aplica_filtro_hora = tiene_hi or tiene_hf
        hi_apl: Optional[time] = hora_inicial
        hf_apl: Optional[time] = hora_final
        if aplica_filtro_hora:
            if tiene_hi and not tiene_hf:
                hf_apl = time(23, 59, 59)
            elif tiene_hf and not tiene_hi:
                hi_apl = time(0, 0, 0)
            if hi_apl is None:
                hi_apl = time(0, 0, 0)
            if hf_apl is None:
                hf_apl = time(23, 59, 59)
        else:
            hi_apl = None
            hf_apl = None

        return cls(
            fecha_inicial=fecha_inicial,
            fecha_final=fecha_final,
            bodega_ids=bodega_ids,
            modo=modo,
            incluir_nc=bool(incluir_nc),
            incluir_recibos_pos=bool(incluir_recibos),
            formas_pago=formas,
            tercero_id=tercero_id,
            aplica_filtro_hora=aplica_filtro_hora,
            hora_inicial_aplicada=hi_apl,
            hora_final_aplicada=hf_apl,
            tipos_doc=tipos_doc_desde_peticion(qp),
        )

    def rango_created_at(self) -> Optional[Tuple[datetime, datetime]]:
        """Rango inclusivo en ``created_at`` si aplica filtro por hora."""
        if not self.aplica_filtro_hora:
            return None
        assert self.hora_inicial_aplicada is not None
        assert self.hora_final_aplicada is not None
        ini = datetime.combine(self.fecha_inicial, self.hora_inicial_aplicada)
        fin = datetime.combine(self.fecha_final, self.hora_final_aplicada)
        if settings.USE_TZ:
            tz = django_tz.get_current_timezone()
            ini = django_tz.make_aware(ini, tz)
            fin = django_tz.make_aware(fin, tz)
        return ini, fin
