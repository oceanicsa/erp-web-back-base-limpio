"""
Lógica de negocio: listado, apertura, cierre y re-apertura de día (control diario POS).
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from django.db import IntegrityError, transaction
from django.db.models import Count, Max, Q, Sum
from django.utils import timezone

from ewoa.common.errors.errores_periodo import PeriodoClosedError, PeriodoNotFoundError
from ewoa.common.utils.periodo_utils import obtener_periodo
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.documentos import (
    Documento,
    EstadoEnvioChoices,
    EstadoPagoChoices,
)
from ewoa.pos.errors.errores_control_diario import (
    PosControlDiarioCierreBloqueadoError,
    PosControlDiarioDatosError,
    PosControlDiarioDiaCerradoError,
    PosControlDiarioDiaExistenteError,
    PosControlDiarioDiaPrevioAperturadoError,
    PosControlDiarioPermissionError,
    PosControlDiarioReaperturaYaAperturadoError,
)
from ewoa.pos.models.control_diario import PosControlDiario
from ewoa.pos.services.cuadre_caja_payload import (
    CuadreCajaContextoOperativo,
    construir_cuadre_caja_payload,
)
from ewoa.pos.utils.documento_pos_filtros import q_factura_venta_cuadre
from ewoa.pos.utils.fecha_operativa import q_fecha_operativa_documento

# Alerta operativa si el reenvío DIAN automático al cerrar día falla.
EMAIL_ALERTA_REENVIO_DIAN_CIERRE = "dosorio@oceanicsa.com"

PERMISSION_VIEW = "pos.view_poscontroldiario"
PERMISSION_ABRIR_DIA = "pos.abrir_dia_poscontroldiario"
PERMISSION_CERRAR_DIA = "pos.cerrar_dia_poscontroldiario"
PERMISSION_REAPERTURAR_DIA = "pos.reaperturar_dia_poscontroldiario"
PERMISSION_CUADRE_CAJA = "pos.cuadre_caja_poscontroldiario"

_PERMISOS_ACCION_CONTROL_DIARIO = (
    PERMISSION_ABRIR_DIA,
    PERMISSION_CERRAR_DIA,
    PERMISSION_REAPERTURAR_DIA,
)

logger = logging.getLogger(__name__)

_MAX_DOCS_EN_RESPUESTA = 50


@dataclass(frozen=True)
class _OperacionContexto:
    fecha_d: date
    bodega_id: int
    bodega: Bodega


def _validate_permission(
    user,
    permission: str,
    *,
    es_apertura: bool = True,
    es_reapertura: bool = False,
    es_cierre: bool = False,
) -> None:
    is_authenticated = getattr(user, "is_authenticated", False)
    if not is_authenticated or not user.has_perm(permission):
        raise PosControlDiarioPermissionError(
            es_apertura=es_apertura,
            es_reapertura=es_reapertura,
            es_cierre=es_cierre,
        )


def _usuario_puede_consultar_control_diario(user) -> bool:
    """Quien puede ver el modelo o ejecutar abrir/cerrar/reaperturar puede leer contexto/listados."""
    if not getattr(user, "is_authenticated", False):
        return False
    if user.has_perm(PERMISSION_VIEW):
        return True
    return any(user.has_perm(p) for p in _PERMISOS_ACCION_CONTROL_DIARIO)


def _usuario_puede_cuadre_caja(user) -> bool:
    """Cuadre: permiso explícito o misma capacidad de consulta que listados/contexto."""
    if not getattr(user, "is_authenticated", False):
        return False
    if user.has_perm(PERMISSION_CUADRE_CAJA):
        return True
    return _usuario_puede_consultar_control_diario(user)


def validate_permissions_cuadre_caja(user) -> None:
    if _usuario_puede_cuadre_caja(user):
        return
    _validate_permission(
        user,
        PERMISSION_CUADRE_CAJA,
        es_apertura=False,
        es_reapertura=False,
        es_cierre=False,
    )


def validate_permissions_lectura(user) -> None:
    if _usuario_puede_consultar_control_diario(user):
        return
    _validate_permission(
        user, PERMISSION_VIEW, es_apertura=False, es_reapertura=False, es_cierre=False
    )


def validate_permissions_apertura(user) -> None:
    _validate_permission(user, PERMISSION_ABRIR_DIA)


def validate_permissions_cierre(user) -> None:
    _validate_permission(user, PERMISSION_CERRAR_DIA, es_apertura=False, es_cierre=True)


def validate_permissions_reapertura(user) -> None:
    _validate_permission(
        user,
        PERMISSION_REAPERTURAR_DIA,
        es_apertura=False,
        es_reapertura=True,
    )


def _is_blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _parse_fecha(value: Any, *, mensaje_requerida: str | None = None) -> date:
    if _is_blank(value):
        msg = mensaje_requerida or "Indique la fecha del día."
        raise PosControlDiarioDatosError(
            mensaje=msg,
            campo="fecha",
            solucion="Escriba la fecha con año, mes y día (por ejemplo 2026-03-15) o elija el día en el calendario.",
        )
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value).strip()[:10])
    except (TypeError, ValueError) as exc:
        raise PosControlDiarioDatosError(
            mensaje="La fecha no es correcta.",
            campo="fecha",
            solucion="Revise día, mes y año; el año debe tener cuatro dígitos.",
        ) from exc


def _parse_conteo_efectivo_cierre(
    data: dict[str, Any],
) -> tuple[Decimal | None, list[dict[str, Any]] | None]:
    raw = data.get("conteo_efectivo")
    if raw is None:
        return None, None
    if not isinstance(raw, dict):
        raise PosControlDiarioDatosError(
            mensaje="El conteo de efectivo no tiene un formato válido.",
            campo="conteo_efectivo",
            solucion="Envíe total y denominaciones como objeto JSON.",
        )
    total_raw = raw.get("total")
    if total_raw is None or str(total_raw).strip() == "":
        raise PosControlDiarioDatosError(
            mensaje="Indique el total del efectivo contado.",
            campo="conteo_efectivo.total",
            solucion="Sume las denominaciones o ingrese el total contado.",
        )
    try:
        total = Decimal(str(total_raw))
    except Exception:
        raise PosControlDiarioDatosError(
            mensaje="El total del efectivo contado no es un número válido.",
            campo="conteo_efectivo.total",
            solucion="Use solo números para el total contado.",
        )
    if total < 0:
        raise PosControlDiarioDatosError(
            mensaje="El efectivo contado no puede ser negativo.",
            campo="conteo_efectivo.total",
            solucion="Revise las cantidades por denominación.",
        )

    filas_raw = raw.get("denominaciones")
    filas: list[dict[str, Any]] = []
    if filas_raw is not None:
        if not isinstance(filas_raw, list):
            raise PosControlDiarioDatosError(
                mensaje="Las denominaciones del conteo no son válidas.",
                campo="conteo_efectivo.denominaciones",
                solucion="Envíe una lista de objetos con valor y cantidad.",
            )
        for idx, item in enumerate(filas_raw):
            if not isinstance(item, dict):
                raise PosControlDiarioDatosError(
                    mensaje=f"La denominación #{idx + 1} no es válida.",
                    campo="conteo_efectivo.denominaciones",
                    solucion="Cada fila debe incluir valor y cantidad.",
                )
            try:
                valor = Decimal(str(item.get("valor")))
                cantidad = int(item.get("cantidad"))
            except Exception:
                raise PosControlDiarioDatosError(
                    mensaje=f"La denominación #{idx + 1} tiene datos inválidos.",
                    campo="conteo_efectivo.denominaciones",
                    solucion="Use valor numérico y cantidad entera no negativa.",
                )
            if valor <= 0 or cantidad < 0:
                raise PosControlDiarioDatosError(
                    mensaje=f"La denominación #{idx + 1} no puede ser negativa o cero.",
                    campo="conteo_efectivo.denominaciones",
                    solucion="Revise valor y cantidad de cada denominación.",
                )
            filas.append(
                {
                    "valor": float(valor),
                    "cantidad": cantidad,
                    "subtotal": float(valor * cantidad),
                    "label": (str(item.get("label") or "").strip() or None),
                }
            )
    return total, filas or None


def _parse_base_inicial(value: Any) -> Decimal:
    if value is None or (isinstance(value, str) and not value.strip()):
        return Decimal("0")
    try:
        dec = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise PosControlDiarioDatosError(
            mensaje="El valor de la base inicial de caja no es válido.",
            campo="base_inicial",
            solucion="Escriba solo números, sin letras; puede usar coma o punto para decimales.",
        ) from exc
    if dec < 0:
        raise PosControlDiarioDatosError(
            mensaje="La base inicial no puede ser negativa.",
            campo="base_inicial",
            solucion="Indique cero o un importe positivo.",
        )
    return dec


def _usuario_texto(u) -> str:
    if u is None:
        return ""
    return getattr(u, "username", None) or str(u.pk)


def _to_dict(row: PosControlDiario) -> dict[str, Any]:
    return {
        "id": row.id,
        "fecha": row.fecha.isoformat(),
        "bodega": row.bodega_id,
        "bodega_desc": row.bodega.descripcion if row.bodega_id else "",
        "esta_aperturado": row.esta_aperturado,
        "fecha_hora_aperturado": (
            row.fecha_hora_aperturado.isoformat() if row.fecha_hora_aperturado else None
        ),
        "fecha_hora_cerrado": (
            row.fecha_hora_cerrado.isoformat() if row.fecha_hora_cerrado else None
        ),
        "usuario_aperturo": _usuario_texto(row.usuario_aperturo),
        "usuario_cerro": _usuario_texto(row.usuario_cerro),
        "base_inicial": row.base_inicial,
        "efectivo_contado": row.efectivo_contado,
        "conteo_denominaciones": row.conteo_denominaciones,
    }


def _validar_periodo_para_fecha(fecha_d: date) -> None:
    periodo = obtener_periodo(fecha_d.year, fecha_d.month)
    if periodo is None:
        raise PeriodoNotFoundError()
    if periodo.esta_cerrado():
        raise PeriodoClosedError()


def _obtener_bodega_id_usuario(user, *, solucion: str) -> int:
    bodega_id = getattr(user, "bodega_id", None)
    if not bodega_id:
        raise PosControlDiarioDatosError(
            mensaje="Su usuario no tiene ninguna caja (punto de venta) asignada.",
            campo="bodega",
            solucion=solucion,
        )
    return bodega_id


def _obtener_bodega_o_error(bodega_id: int) -> Bodega:
    bodega = Bodega.objects.filter(pk=bodega_id).first()
    if not bodega:
        raise PosControlDiarioDatosError(
            mensaje="La caja asignada a su usuario no existe o no está disponible.",
            campo="bodega",
            solucion="Póngase en contacto con el administrador para revisar su punto de venta.",
        )
    return bodega


def _construir_contexto_operacion(
    user,
    *,
    fecha_raw: Any,
    mensaje_fecha_requerida: str,
    solucion_sin_bodega: str,
) -> _OperacionContexto:
    fecha_d = _parse_fecha(fecha_raw, mensaje_requerida=mensaje_fecha_requerida)
    bodega_id = _obtener_bodega_id_usuario(user, solucion=solucion_sin_bodega)
    bodega = _obtener_bodega_o_error(bodega_id)
    _validar_periodo_para_fecha(fecha_d)
    return _OperacionContexto(fecha_d=fecha_d, bodega_id=bodega_id, bodega=bodega)


def _obtener_control_abierto_o_error(fecha_d: date, bodega_id: int) -> PosControlDiario:
    control = PosControlDiario.objects.filter(
        fecha=fecha_d, bodega_id=bodega_id
    ).first()
    if control is None or not control.esta_aperturado:
        raise PosControlDiarioDiaCerradoError()
    return control


def _documento_es_pos_touch(doc: Documento) -> bool:
    """Touch POS: mesa asignada y fecha calendario igual a la operativa."""
    if not doc.mesa_id or doc.fecha is None or doc.fecha_cierre is None:
        return False
    return doc.fecha == doc.fecha_cierre


def _documento_resumen_cierre(doc: Documento) -> dict[str, Any]:
    return {
        "id": doc.id,
        "prefijo": doc.prefijo,
        "numero_documento": doc.numero_documento,
        "tipo_codigo": doc.tipo_de_documento.codigo,
        "tipo_de_documento_id": doc.tipo_de_documento_id,
        "mesa_id": doc.mesa_id,
        "es_pos": _documento_es_pos_touch(doc),
    }


def _documentos_sin_pagar_requieren_pago(
    fecha_d: date, prefijo: str, bodega_id: int
) -> list[Documento]:
    pref = (prefijo or "").strip()
    qs = (
        Documento.objects.filter(
            q_fecha_operativa_documento(fecha_d, prefijo=pref),
            anulado=False,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
        )
        .filter(q_factura_venta_cuadre(bodega_id=bodega_id))
        .select_related("tipo_de_documento")
        .distinct()
        .order_by("id")
    )
    return list(qs)


def _documentos_electronicos_pendientes_envio(
    fecha_d: date, prefijo: str
) -> list[Documento]:
    """
    Documentos electrónicos pendientes de envío DIAN (aviso informativo DOCINV_051).

    No bloquean el cierre: al cerrar se intenta reenviar automáticamente.

    Criterio:
    - Solo documentos con ``tipo_de_documento.es_documento_electronico`` y
      ``fecha_cierre`` / ``prefijo`` / no anulados.
    - Si **no** existe ninguna fila en ``DocumentoElectronico``: pendiente.
    - Si existe al menos una: se toma el registro con **mayor** ``id`` (último
      intento). Cuenta como enviado solo si
      ``estado_envio == EstadoEnvioChoices.ENVIADO``.
    """
    pref = (prefijo or "").strip()
    candidatos = (
        Documento.objects.filter(
            q_fecha_operativa_documento(fecha_d, prefijo=pref),
            anulado=False,
            tipo_de_documento__es_documento_electronico=True,
        )
        .select_related("tipo_de_documento")
        .prefetch_related("documentos_electronicos")
    )
    pendientes: list[Documento] = []
    for doc in candidatos:
        electronicos = list(doc.documentos_electronicos.all())
        if not electronicos:
            pendientes.append(doc)
            continue
        ultimo = max(electronicos, key=lambda e: e.id)
        if ultimo.estado_envio != EstadoEnvioChoices.ENVIADO:
            pendientes.append(doc)
    return pendientes


def _armar_bloqueos_cierre(fecha_d: date, bodega: Bodega) -> list[dict[str, Any]]:
    """Solo impedimentos reales de cierre (p. ej. documentos sin pagar)."""
    from ewoa.pos.services.proceso_diario_config_service import (
        ProcesoDiarioConfigService,
    )

    db_alias = getattr(bodega._state, "db", None)
    bloqueos: list[dict[str, Any]] = list(
        ProcesoDiarioConfigService.impedimentos_cierre_restaurante(
            db_alias,
            bodega_id=bodega.id,
            fecha_d=fecha_d,
            prefijo_caja=bodega.prefijo or "",
        )
    )
    sin_pagar = _documentos_sin_pagar_requieren_pago(fecha_d, bodega.prefijo, bodega.id)
    if sin_pagar:
        n = len(sin_pagar)
        muestra = sin_pagar[:_MAX_DOCS_EN_RESPUESTA]
        bloqueos.append(
            {
                "code": "DOCINV_011",
                "message": f"Existen {n} documento(s) sin pagar que requieren forma de pago.",
                "solution": "Debe pagar los documentos",
                "cantidad": n,
                "documentos": [_documento_resumen_cierre(d) for d in muestra],
                "field": "documento",
            }
        )
    return bloqueos


def _armar_avisos_cierre(fecha_d: date, bodega: Bodega) -> list[dict[str, Any]]:
    """Avisos informativos (no bloquean): pendientes DIAN, etc."""
    sin_enviar = _documentos_electronicos_pendientes_envio(fecha_d, bodega.prefijo)
    avisos: list[dict[str, Any]] = []
    if sin_enviar:
        n = len(sin_enviar)
        muestra = sin_enviar[:_MAX_DOCS_EN_RESPUESTA]
        avisos.append(
            {
                "code": "DOCINV_051",
                "message": f"Existen {n} documento(s) electrónico(s) no enviados a la DIAN.",
                "solution": (
                    "Es informativo: al cerrar el día se reenviarán a la DIAN "
                    "y su fecha se actualizará a la fecha actual de Colombia (hoy)."
                ),
                "cantidad": n,
                "documentos": [_documento_resumen_cierre(d) for d in muestra],
                "field": "documento_electronico",
            }
        )
    return avisos


def _mensaje_error_reenvio(exc: BaseException) -> str:
    detail = getattr(exc, "detail", None)
    if isinstance(detail, dict):
        msg = detail.get("message")
        if msg:
            return str(msg)
        errors = detail.get("errors") or []
        if errors and isinstance(errors[0], dict) and errors[0].get("message"):
            return str(errors[0]["message"])
    return str(exc)


def _razon_social_empresa(empresa_id: int | None) -> str:
    if not empresa_id:
        return "Empresa no identificada"
    try:
        from ewoa.core.models.suscriptor import SuscriptorEmpresa

        empresa = (
            SuscriptorEmpresa.objects.using("default")
            .filter(pk=empresa_id)
            .only("razon_social")
            .first()
        )
        if empresa and (empresa.razon_social or "").strip():
            return empresa.razon_social.strip()
    except Exception:
        logger.exception(
            "No se pudo obtener razón social de empresa_id=%s para alerta DIAN",
            empresa_id,
        )
    return f"Empresa id {empresa_id}"


def _enviar_alerta_reenvio_dian_cierre(
    *,
    empresa_id: int | None,
    db_name: str,
    fecha_d: date,
    prefijo: str,
    errores: list[dict[str, Any]],
) -> None:
    if not errores:
        return

    razon_social = _razon_social_empresa(empresa_id)
    dia_fmt = fecha_d.strftime("%d/%m/%Y")

    lineas_docs: list[str] = []
    for err in errores[:50]:
        pref = (err.get("prefijo") or prefijo or "").strip()
        num = str(err.get("numero") or "").strip()
        ident = (
            f"{pref}-{num}"
            if pref or num
            else f"documento_id={err.get('documento_id')}"
        )
        motivo = (err.get("error") or "Error no especificado").strip()
        lineas_docs.append(f"- {ident}: {motivo}")
    if len(errores) > 50:
        lineas_docs.append(f"- … y {len(errores) - 50} documento(s) más")

    # Párrafos separados con \\n\\n para la plantilla transaccional HTML.
    cuerpo = (
        "Se presentaron fallos al reenviar documentos electrónicos a la DIAN "
        "al cerrar el día.\n\n"
        f"Empresa: {razon_social}\n\n"
        f"Día cerrado: {dia_fmt}\n\n"
        f"Documentos no enviados ({len(errores)}):\n" + "\n".join(lineas_docs)
    )
    asunto = f"[Oceanic] Fallo reenvío DIAN — {razon_social} — día {dia_fmt}"
    try:
        from ewoa.common.utils.enviar_correo import EnvioCorreo

        EnvioCorreo.enviar_correo_servidor_oceanic(
            correos=[EMAIL_ALERTA_REENVIO_DIAN_CIERRE],
            asunto=asunto,
            mensaje=cuerpo,
        )
    except Exception:
        logger.exception(
            "No se pudo enviar alerta de reenvío DIAN al cerrar día "
            "(empresa=%s fecha=%s)",
            empresa_id,
            fecha_d,
        )


def _ejecutar_reenvio_dian_cierre_background(
    *,
    empresa_id: int | None,
    db_name: str,
    fecha_d: date,
    prefijo: str,
    documento_ids: list[int],
) -> None:
    """Reenvío DIAN post-cierre; fallos no revierten el cierre (solo alerta por correo)."""
    from ewoa.core.middleware import clear_current_db_name, set_current_db_name
    from ewoa.core.services.company_db_resolver import CompanyDbResolver
    from ewoa.inventory.services.documento_services import DocumentoService
    from ewoa.inventory.services.reenvio_facturacion_electronica_service import (
        ejecutar_envio_facturacion_electronica,
    )

    if not documento_ids:
        return

    errores: list[dict[str, Any]] = []
    try:
        if empresa_id is not None:
            try:
                db_name = CompanyDbResolver.resolve_company_db(empresa_id)
            except Exception:
                logger.exception(
                    "No se pudo resolver BD empresa %s para reenvío DIAN al cerrar",
                    empresa_id,
                )
        set_current_db_name(db_name)
        for doc_id in documento_ids:
            resumen = {"documento_id": doc_id, "prefijo": prefijo, "numero": ""}
            try:
                doc = (
                    Documento.objects.using(db_name)
                    .select_related("tipo_de_documento")
                    .filter(pk=doc_id)
                    .first()
                )
                if doc is not None:
                    resumen["prefijo"] = doc.prefijo or prefijo
                    resumen["numero"] = str(doc.numero_documento or "")
                    # Fecha calendario Colombia (no la del día que se cierra).
                    DocumentoService._actualizar_fecha_para_envio_electronico_si_aplica(
                        doc, user=None
                    )
                ejecutar_envio_facturacion_electronica(
                    documento_id=doc_id,
                    db_name=db_name,
                    user=None,
                    company_id_override=empresa_id,
                )
            except Exception as exc:
                resumen["error"] = _mensaje_error_reenvio(exc)
                errores.append(resumen)
                logger.warning(
                    "Fallo reenvío DIAN al cerrar día doc=%s: %s",
                    doc_id,
                    resumen["error"],
                )
    except Exception:
        logger.exception(
            "Error inesperado en reenvío DIAN al cerrar día (empresa=%s)",
            empresa_id,
        )
        errores.append(
            {
                "documento_id": None,
                "prefijo": prefijo,
                "numero": "",
                "error": "Error inesperado en el proceso de reenvío automático",
            }
        )
    finally:
        clear_current_db_name()
        try:
            from django.db import connections

            connections[db_name].close()
        except Exception:
            pass

    if errores:
        _enviar_alerta_reenvio_dian_cierre(
            empresa_id=empresa_id,
            db_name=db_name,
            fecha_d=fecha_d,
            prefijo=prefijo,
            errores=errores,
        )


def _programar_reenvio_dian_al_cerrar(
    *,
    user,
    fecha_d: date,
    bodega: Bodega,
) -> int:
    """
    Programa reenvío DIAN en background tras commit del cierre.
    Devuelve cantidad de documentos programados.
    """
    pendientes = _documentos_electronicos_pendientes_envio(fecha_d, bodega.prefijo)
    if not pendientes:
        return 0

    documento_ids = [d.id for d in pendientes]
    empresa_id = getattr(user, "empresa_id", None)
    from ewoa.core.services.company_db_resolver import get_company_db_name

    db_name = get_company_db_name(empresa_id) or "default"
    prefijo = bodega.prefijo or ""

    def _lanzar() -> None:
        threading.Thread(
            target=_ejecutar_reenvio_dian_cierre_background,
            kwargs={
                "empresa_id": empresa_id,
                "db_name": db_name,
                "fecha_d": fecha_d,
                "prefijo": prefijo,
                "documento_ids": documento_ids,
            },
            daemon=True,
            name=f"reenvio-dian-cierre-{fecha_d}-{prefijo}",
        ).start()

    transaction.on_commit(_lanzar)
    return len(documento_ids)


class ControlDiarioAbrirDiaService:
    def __init__(self, user, data: dict[str, Any]):
        self._user = user
        self._data = data
        self._bodega: Bodega | None = None
        self._bodega_id: int | None = None
        self._fecha: date | None = None
        self._base_inicial: Decimal = Decimal("0")

    def aperturar_dia(self) -> dict[str, Any]:
        validate_permissions_apertura(self._user)
        self._parsear_entrada()
        self._obtener_bodega_del_usuario()
        self._validar_fecha_aperturar()
        creado = self._abrir_dia()
        return _to_dict(self._get_dia_aperturado(creado.pk))

    def _parsear_entrada(self) -> None:
        self._fecha = _parse_fecha(self._data.get("fecha"))
        self._base_inicial = _parse_base_inicial(self._data.get("base_inicial"))

    def _obtener_bodega_del_usuario(self) -> None:
        self._bodega_id = _obtener_bodega_id_usuario(
            self._user,
            solucion="Pida al administrador que le asigne una caja antes de abrir el día.",
        )
        self._bodega = _obtener_bodega_o_error(self._bodega_id)

    def _validar_fecha_aperturar(self) -> None:
        if self._fecha is None or self._bodega_id is None:
            raise PosControlDiarioDatosError(
                mensaje="Faltan datos para abrir el día en caja.",
                campo="fecha",
                solucion="Indique la fecha y compruebe que su usuario tenga caja asignada.",
            )

        _validar_periodo_para_fecha(self._fecha)
        self._validar_fecha_no_futura()
        self._validar_fecha_no_aperturada()
        self._validar_no_aperture_fecha_anterior_a_dia_existente()
        self._validar_no_exista_dia_aperturado()

    def _validar_fecha_no_futura(self) -> None:
        if self._fecha is None:
            return
        hoy = timezone.localdate()
        if self._fecha > hoy:
            shoy = hoy.strftime("%d/%m/%Y")
            raise PosControlDiarioDatosError(
                mensaje=(
                    "No puede abrir un día con fecha posterior a la fecha actual "
                    f"({shoy})."
                ),
                campo="fecha",
                solucion=f"Seleccione una fecha igual o anterior al {shoy}.",
            )

    def _validar_fecha_no_aperturada(self) -> None:
        if self._fecha is None or self._bodega_id is None:
            return
        existente_misma_fecha = PosControlDiario.objects.filter(
            fecha=self._fecha, bodega_id=self._bodega_id
        ).first()
        if existente_misma_fecha is not None:
            raise PosControlDiarioDiaExistenteError(
                dia_ya_aperturado=bool(existente_misma_fecha.esta_aperturado)
            )

    def _validar_no_aperture_fecha_anterior_a_dia_existente(self) -> None:
        if self._fecha is None or self._bodega_id is None:
            return
        max_fecha_registro = PosControlDiario.objects.filter(
            bodega_id=self._bodega_id
        ).aggregate(m=Max("fecha"))["m"]
        if max_fecha_registro is not None and self._fecha < max_fecha_registro:
            sfecha = max_fecha_registro.strftime("%d/%m/%Y")
            raise PosControlDiarioDatosError(
                mensaje=(
                    "No puede abrir un día anterior al último que ya quedó registrado "
                    f"en esta caja ({sfecha})."
                ),
                campo="fecha",
                solucion=(
                    f"El último día registrado en esta caja es el {sfecha}. "
                    "Elija esa fecha o una posterior."
                ),
            )

    def _validar_no_exista_dia_aperturado(self) -> None:
        if self._fecha is None or self._bodega_id is None:
            return
        ultimo_previo = (
            PosControlDiario.objects.filter(
                bodega_id=self._bodega_id, fecha__lt=self._fecha
            )
            .order_by("-fecha")
            .first()
        )
        if ultimo_previo is not None and ultimo_previo.esta_aperturado:
            raise PosControlDiarioDiaPrevioAperturadoError()

    def _abrir_dia(self) -> PosControlDiario:
        if self._fecha is None or self._bodega_id is None:
            raise PosControlDiarioDatosError(
                mensaje="Faltan datos para abrir el día en caja.",
                campo="fecha",
                solucion="Indique la fecha y compruebe que su usuario tenga caja asignada.",
            )
        ahora = timezone.now()
        try:
            with transaction.atomic():
                return PosControlDiario.objects.create(
                    fecha=self._fecha,
                    bodega_id=self._bodega_id,
                    esta_aperturado=True,
                    fecha_hora_aperturado=ahora,
                    usuario_aperturo_id=self._user.pk,
                    base_inicial=self._base_inicial,
                )
        except IntegrityError as exc:
            # En concurrencia, dos requests pueden pasar validaciones previas y
            # chocar por unique(fecha, bodega). Traducimos a error de dominio.
            raise PosControlDiarioDiaExistenteError(dia_ya_aperturado=True) from exc

    @staticmethod
    def _get_dia_aperturado(control_id: int) -> PosControlDiario:
        return PosControlDiario.objects.select_related(
            "bodega", "usuario_aperturo", "usuario_cerro"
        ).get(pk=control_id)


class _ValidarCierreDiaUseCase:
    def __init__(self, user, data: dict[str, Any]):
        self.user = user
        self.data = data

    def execute(self) -> dict[str, Any]:
        validate_permissions_cierre(self.user)
        contexto = _construir_contexto_operacion(
            self.user,
            fecha_raw=self.data.get("fecha"),
            mensaje_fecha_requerida="Indique la fecha del día que desea cerrar.",
            solucion_sin_bodega="Pida al administrador que le asigne una caja antes de cerrar el día.",
        )
        _obtener_control_abierto_o_error(contexto.fecha_d, contexto.bodega_id)

        bloqueos = _armar_bloqueos_cierre(contexto.fecha_d, contexto.bodega)
        avisos = _armar_avisos_cierre(contexto.fecha_d, contexto.bodega)
        if bloqueos:
            raise PosControlDiarioCierreBloqueadoError(bloqueos, avisos=avisos)

        return {
            "valido": True,
            "fecha": contexto.fecha_d.isoformat(),
            "avisos": avisos,
        }


class _CerrarDiaUseCase:
    def __init__(self, user, data: dict[str, Any]):
        self.user = user
        self.data = data

    def execute(self) -> dict[str, Any]:
        validate_permissions_cierre(self.user)
        contexto = _construir_contexto_operacion(
            self.user,
            fecha_raw=self.data.get("fecha"),
            mensaje_fecha_requerida="Indique la fecha del día que desea cerrar.",
            solucion_sin_bodega="Pida al administrador que le asigne una caja antes de cerrar el día.",
        )
        control = _obtener_control_abierto_o_error(contexto.fecha_d, contexto.bodega_id)

        bloqueos = _armar_bloqueos_cierre(contexto.fecha_d, contexto.bodega)
        avisos = _armar_avisos_cierre(contexto.fecha_d, contexto.bodega)
        if bloqueos:
            raise PosControlDiarioCierreBloqueadoError(bloqueos, avisos=avisos)

        efectivo_contado, conteo_denominaciones = _parse_conteo_efectivo_cierre(
            self.data
        )

        ahora = timezone.now()
        with transaction.atomic():
            # Capturar pendientes DIAN antes de marcar cerrado; el reenvío
            # corre en background y no debe abortar el cierre.
            programados = _programar_reenvio_dian_al_cerrar(
                user=self.user,
                fecha_d=contexto.fecha_d,
                bodega=contexto.bodega,
            )
            control.esta_aperturado = False
            control.fecha_hora_cerrado = ahora
            control.usuario_cerro_id = self.user.pk
            update_fields = [
                "esta_aperturado",
                "fecha_hora_cerrado",
                "usuario_cerro",
            ]
            if efectivo_contado is not None:
                control.efectivo_contado = efectivo_contado
                control.conteo_denominaciones = conteo_denominaciones
                update_fields.extend(["efectivo_contado", "conteo_denominaciones"])
            control.save(update_fields=update_fields)

        actualizado = PosControlDiario.objects.select_related(
            "bodega", "usuario_aperturo", "usuario_cerro"
        ).get(pk=control.pk)
        payload = _to_dict(actualizado)
        payload["avisos"] = avisos
        payload["reenvio_dian_programado"] = programados
        return payload


class _ReaperturarDiaUseCase:
    def __init__(self, user, data: dict[str, Any]):
        self.user = user
        self.data = data

    def execute(self) -> dict[str, Any]:
        validate_permissions_reapertura(self.user)
        fecha_d = _parse_fecha(
            self.data.get("fecha"),
            mensaje_requerida="Indique la fecha del día que desea volver a abrir.",
        )
        bodega_id = _obtener_bodega_id_usuario(
            self.user,
            solucion="Pida al administrador que le asigne una caja antes de reabrir el día.",
        )
        _obtener_bodega_o_error(bodega_id)

        _validar_periodo_para_fecha(fecha_d)

        control = PosControlDiario.objects.filter(
            fecha=fecha_d, bodega_id=bodega_id
        ).first()
        if control is None:
            raise PosControlDiarioDatosError(
                mensaje="No hay ningún registro de ese día en su caja.",
                campo="fecha",
                solucion="Revise la fecha o confirme que está en el punto de venta correcto.",
            )

        ultimo_fecha = PosControlDiario.objects.filter(bodega_id=bodega_id).aggregate(
            m=Max("fecha")
        )["m"]
        if ultimo_fecha is None or fecha_d != ultimo_fecha:
            raise PosControlDiarioDatosError(
                mensaje="Solo puede reabrir el último día que consta en esta caja.",
                campo="fecha",
                solucion="Si hay días posteriores sin cerrar o sin regularizar, resuélvalos antes de reabrir este.",
            )

        if control.esta_aperturado:
            raise PosControlDiarioReaperturaYaAperturadoError()

        ahora = timezone.now()
        with transaction.atomic():
            control.esta_aperturado = True
            control.save(update_fields=["esta_aperturado"])

        logger.info(
            "POS re-apertura día: fecha=%s bodega_id=%s usuario_id=%s en=%s",
            fecha_d.isoformat(),
            bodega_id,
            getattr(self.user, "pk", None),
            ahora.isoformat(),
        )

        actualizado = PosControlDiario.objects.select_related(
            "bodega", "usuario_aperturo", "usuario_cerro"
        ).get(pk=control.pk)
        return _to_dict(actualizado)


class PosControlDiarioService:
    @staticmethod
    def validate_permissions_lectura(user) -> None:
        validate_permissions_lectura(user)

    @staticmethod
    def validate_permissions_cuadre_caja(user) -> None:
        validate_permissions_cuadre_caja(user)

    @staticmethod
    def validate_permissions_apertura(user) -> None:
        validate_permissions_apertura(user)

    @staticmethod
    def validate_permissions_cierre(user) -> None:
        validate_permissions_cierre(user)

    @staticmethod
    def validate_permissions_reapertura(user) -> None:
        validate_permissions_reapertura(user)

    @staticmethod
    def listar_por_fecha(user, fecha_raw: Any) -> list[dict[str, Any]]:
        validate_permissions_lectura(user)
        fecha_d = _parse_fecha(fecha_raw, mensaje_requerida="Se requiere fecha")
        bodega_id = _obtener_bodega_id_usuario(
            user,
            solucion="Asigne una bodega al usuario para consultar el cuadre de caja",
        )
        bodega = _obtener_bodega_o_error(bodega_id)

        return [
            _to_dict(r)
            for r in PosControlDiario.objects.filter(fecha=fecha_d, bodega=bodega)
            .select_related("bodega", "usuario_aperturo", "usuario_cerro")
            .order_by("fecha")
        ]

    @staticmethod
    def obtener_contexto_apertura(user) -> dict[str, Any]:
        """
        Datos para el formulario de apertura: fecha de sistema, bodega, último
        control y fecha inmediata sugerida (última + 1 día, o fecha sistema).
        """
        validate_permissions_lectura(user)

        fecha_sistema = timezone.localdate()
        bodega_id = getattr(user, "bodega_id", None)
        if not bodega_id:
            from ewoa.pos.services.proceso_diario_operacion_service import (
                ProcesoDiarioOperacionService,
            )

            return {
                "fecha_sistema": fecha_sistema.isoformat(),
                "bodega_id": None,
                "bodega_descripcion": "",
                "bodega_prefijo": "",
                "ultima_fecha": None,
                "ultima_esta_aperturado": False,
                "ultima_fecha_cerrada": None,
                "siguiente_fecha_inmediata": fecha_sistema.isoformat(),
                "dia_abierto": False,
                **ProcesoDiarioOperacionService.payload_para_front(),
            }

        bodega = Bodega.objects.filter(pk=bodega_id).first()
        bodega_desc = bodega.descripcion if bodega else ""
        bodega_prefijo = bodega.prefijo if bodega else ""

        ultimo = (
            PosControlDiario.objects.filter(bodega_id=bodega_id)
            .order_by("-fecha")
            .first()
        )
        ultima_fecha = ultimo.fecha.isoformat() if ultimo else None
        ultima_abierta = bool(ultimo and ultimo.esta_aperturado)
        siguiente = (ultimo.fecha + timedelta(days=1)) if ultimo else fecha_sistema

        ultima_cerrada_row = (
            PosControlDiario.objects.filter(bodega_id=bodega_id, esta_aperturado=False)
            .order_by("-fecha")
            .values_list("fecha", flat=True)
            .first()
        )
        ultima_fecha_cerrada = (
            ultima_cerrada_row.isoformat() if ultima_cerrada_row else None
        )

        from ewoa.pos.services.proceso_diario_operacion_service import (
            ProcesoDiarioOperacionService,
        )

        return {
            "fecha_sistema": fecha_sistema.isoformat(),
            "bodega_id": bodega_id,
            "bodega_descripcion": bodega_desc,
            "bodega_prefijo": bodega_prefijo,
            "ultima_fecha": ultima_fecha,
            "ultima_esta_aperturado": ultima_abierta,
            "ultima_fecha_cerrada": ultima_fecha_cerrada,
            "siguiente_fecha_inmediata": siguiente.isoformat(),
            "dia_abierto": ultima_abierta,
            **ProcesoDiarioOperacionService.payload_para_front(),
        }

    @staticmethod
    def obtener_cuadre_caja_dia_abierto(user) -> dict[str, Any]:
        """
        Retorna el cuadre de caja de la fecha actualmente aperturada para la
        bodega del usuario autenticado.
        """
        validate_permissions_cuadre_caja(user)

        bodega_id = _obtener_bodega_id_usuario(
            user,
            solucion="Pida al administrador que le asigne una caja para poder ver el cuadre.",
        )
        bodega = _obtener_bodega_o_error(bodega_id)

        control_abierto = (
            PosControlDiario.objects.filter(
                bodega_id=bodega_id,
                esta_aperturado=True,
            )
            .order_by("-fecha", "-fecha_hora_aperturado", "-id")
            .first()
        )
        if not control_abierto:
            raise PosControlDiarioDatosError(
                mensaje="No hay ningún día abierto en caja en este momento.",
                campo="fecha",
                solucion="Abra el día operativo para poder ver el cuadre de caja.",
            )

        fecha_d = control_abierto.fecha
        return construir_cuadre_caja_payload(
            CuadreCajaContextoOperativo(
                fecha=fecha_d,
                bodega=bodega,
                control=control_abierto,
            )
        )

    @staticmethod
    def aperturar_dia(user, data: dict) -> dict[str, Any]:
        return ControlDiarioAbrirDiaService(user, data).aperturar_dia()

    @staticmethod
    def validar_cierre_dia(user, data: dict) -> dict[str, Any]:
        return _ValidarCierreDiaUseCase(user, data).execute()

    @staticmethod
    def cerrar_dia(user, data: dict) -> dict[str, Any]:
        return _CerrarDiaUseCase(user, data).execute()

    @staticmethod
    def reaperturar_dia(user, data: dict) -> dict[str, Any]:
        return _ReaperturarDiaUseCase(user, data).execute()
