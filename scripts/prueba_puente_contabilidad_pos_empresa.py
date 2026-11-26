"""
Prueba E2E puente contabilidad POS (recibo ingreso o egreso) en empresa tenant.

  docker exec -e EMPRESA_ID=13 ewoa_testing_django python /app/scripts/prueba_puente_contabilidad_pos_empresa.py
  docker exec -e EMPRESA_ID=13 -e TIPO=egreso ewoa_testing_django python /app/scripts/prueba_puente_contabilidad_pos_empresa.py

Variables:
  TIPO=ingreso|egreso (default ingreso)
  RECIBO_ID — reprocesar un recibo existente
"""

from __future__ import annotations

import os
import sys
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import django

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.test")
django.setup()

from django.contrib.auth import get_user_model
from django.db import connections, transaction

from ewoa.contabilidad.constants.eventos_contabilidad import (
    TIPO_RECIBO_POS_EGRESO,
    TIPO_RECIBO_POS_INGRESO,
    stream_contabilidad,
)
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.models.documento_ct_item import DocumentoCtItem
from ewoa.contabilidad.models.forma_pago_cuenta_contable import FormaPagoCuentaContable
from ewoa.contabilidad.models.pos_recibo_cuenta_contable import (
    PosReciboCuentaContable,
    TipoReciboPosCuentaContableChoices,
)
from ewoa.contabilidad.models.tipo_comprobante import TipoComprobante
from ewoa.common.models.tercero import Tercero
from ewoa.common.models.vendedor import Vendedores
from ewoa.contabilidad.services.contabilidad_event_consumer_service import (
    ContabilidadEventConsumerService,
    consumer_group_contabilidad,
    consumer_name_contabilidad,
)
from ewoa.core.middleware import clear_current_db_name, set_current_db_name
from ewoa.core.models.evento_cola import EventoCola
from ewoa.core.queue import ping_events_redis
from ewoa.core.queue.consumer import EventConsumer
from ewoa.core.services.company_db_resolver import get_company_db_name
from ewoa.core.utils.plan_modulo import empresa_tiene_modulo_contabilidad
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.pos.models.control_diario import PosControlDiario
from ewoa.pos.models.recibos_ingreso_egreso import (
    EstadoInterfazContabilidadChoices,
    PosReciboEgreso,
    PosReciboIngreso,
)
from ewoa.pos.services.pos_recibo_interfaz_contabilidad_service import (
    PosReciboInterfazContabilidadService,
)
from ewoa.pos.services.recibo_egreso_services import PosReciboEgresoService
from ewoa.pos.services.recibo_ingreso_services import PosReciboIngresoService

EMPRESA_ID = int(os.environ.get("EMPRESA_ID", "13"))
RECIBO_ID = os.environ.get("RECIBO_ID")
VALOR = int(os.environ.get("VALOR", "50000"))
CENTRO_COSTO_ID = int(os.environ.get("CENTRO_COSTO_ID", "3"))
TIPO = os.environ.get("TIPO", "ingreso").strip().lower()

if TIPO == TIPO_RECIBO_POS_EGRESO:
    TIPO_RECIBO_POS = TIPO_RECIBO_POS_EGRESO
    TIPO_CUENTA_POS = TipoReciboPosCuentaContableChoices.EGRESO
    RECIBO_MODEL = PosReciboEgreso
    TABLA_RECIBO = "pos_recibo_egreso"
    FK_CT = "pos_recibo_egreso_origen_id"
    CODIGO_TIPO_COMP = "RE"
    FLAG_TIPO_COMP = "pos_recibo_egreso"
    NAT_CAJA_ESPERADA = "C"
    NAT_CONTRA_ESPERADA = "D"
elif TIPO == TIPO_RECIBO_POS_INGRESO:
    TIPO_RECIBO_POS = TIPO_RECIBO_POS_INGRESO
    TIPO_CUENTA_POS = TipoReciboPosCuentaContableChoices.INGRESO
    RECIBO_MODEL = PosReciboIngreso
    TABLA_RECIBO = "pos_recibo_ingreso"
    FK_CT = "pos_recibo_ingreso_origen_id"
    CODIGO_TIPO_COMP = "RI"
    FLAG_TIPO_COMP = "pos_recibo_ingreso"
    NAT_CAJA_ESPERADA = "D"
    NAT_CONTRA_ESPERADA = "C"
else:
    raise SystemExit(f"TIPO no soportado: {TIPO} (use ingreso o egreso)")


def _preparar_tercero_centro_costo(db_alias: str, recibo) -> None:
    tercero = Tercero.objects.using(db_alias).get(pk=recibo.tercero_id)
    if tercero.centro_costo_id is None:
        Tercero.objects.using(db_alias).filter(pk=tercero.pk).update(
            centro_costo_id=CENTRO_COSTO_ID
        )
        tercero.centro_costo_id = CENTRO_COSTO_ID
    recibo.tercero = tercero


def _descubrir_contexto(db_alias: str) -> dict:
    control = (
        PosControlDiario.objects.using(db_alias)
        .filter(esta_aperturado=True)
        .select_related("bodega")
        .order_by("-fecha")
        .first()
    )
    if control is None:
        raise SystemExit(
            "No hay PosControlDiario aperturado. Abra el día en una bodega POS."
        )

    fp_ctb = (
        FormaPagoCuentaContable.objects.using(db_alias)
        .filter(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            activo=True,
        )
        .select_related("forma_pago", "cuenta_contable")
        .first()
    )
    if fp_ctb is None:
        raise SystemExit("Falta FormaPagoCuentaContable para clase FV (1).")

    pos_ctb = (
        PosReciboCuentaContable.objects.using(db_alias)
        .filter(activo=True, tipo_recibo=TIPO_CUENTA_POS)
        .select_related("cuenta_contable")
        .first()
    )
    if pos_ctb is None:
        raise SystemExit(
            f"Falta cuenta contrapartida POS tipo={TIPO_CUENTA_POS}. "
            "Ejecute poblar_pos_recibo_cuenta_contable."
        )

    tipo_comp = (
        TipoComprobante.objects.using(db_alias)
        .filter(**{FLAG_TIPO_COMP: True, "activo": True})
        .first()
    )
    if tipo_comp is None:
        raise SystemExit(
            f"Falta TipoComprobante {CODIGO_TIPO_COMP} ({FLAG_TIPO_COMP}=True)."
        )

    tercero = (
        Tercero.objects.using(db_alias).filter(activo=True).order_by("id").first()
    )
    vendedor = (
        Vendedores.objects.using(db_alias).filter(activo=True).order_by("id").first()
    )
    if not tercero or not vendedor:
        raise SystemExit("No hay tercero/vendedor activos.")

    User = get_user_model()
    user = (
        User.objects.using("default")
        .filter(is_active=True)
        .order_by("id")
        .first()
    )
    if user is None:
        raise SystemExit("No hay usuario activo en BD default.")

    return {
        "bodega_id": control.bodega_id,
        "fecha": control.fecha,
        "forma_pago_id": fp_ctb.forma_pago_id,
        "cuenta_caja": fp_ctb.cuenta_contable.cuenta_contable,
        "cuenta_contra": pos_ctb.cuenta_contable.cuenta_contable,
        "tipo_comp": tipo_comp.codigo,
        "tercero_id": tercero.id,
        "vendedor_id": vendedor.id,
        "user": user,
    }


def _crear_recibo(db_alias: str, ctx: dict):
    user = ctx["user"]
    user.empresa_id = EMPRESA_ID  # type: ignore[attr-defined]
    payload = {
        "bodega": ctx["bodega_id"],
        "tercero": ctx["tercero_id"],
        "vendedor": ctx["vendedor_id"],
        "forma_de_pago": ctx["forma_pago_id"],
        "valor": VALOR,
        "observaciones": f"Prueba E2E puente contabilidad POS {TIPO}",
    }
    if TIPO_RECIBO_POS == TIPO_RECIBO_POS_EGRESO:
        out = PosReciboEgresoService.create_recibo(user, payload)
    else:
        out = PosReciboIngresoService.create_recibo(user, payload)
    recibo_id = out["data"]["id"]
    recibo = RECIBO_MODEL.objects.using(db_alias).get(pk=recibo_id)
    print(
        f"[crear] recibo {TIPO} id={recibo.pk} numero={recibo.numero} "
        f"valor={recibo.valor} contabilidad={out.get('contabilidad')}"
    )
    return recibo


def _consumir_eventos() -> int:
    procesados = ContabilidadEventConsumerService.process_batch(count=10)
    if procesados == 0:
        stream = stream_contabilidad()
        group = consumer_group_contabilidad()
        consumer = consumer_name_contabilidad()
        for msg in EventConsumer.read_pending(
            stream, group, consumer, count=20, block_ms=1
        ):
            try:
                ContabilidadEventConsumerService.handle_envelope(msg.envelope)
                EventConsumer.ack(stream, group, msg.message_id)
                procesados += 1
            except Exception as exc:
                print(f"[consumidor] fallo pendiente {msg.message_id}: {exc}")
    return procesados


def main() -> None:
    print(
        f"=== Prueba puente contabilidad POS {TIPO} empresa {EMPRESA_ID} ==="
    )
    ping_events_redis()
    print("[redis] OK")

    if not empresa_tiene_modulo_contabilidad(EMPRESA_ID):
        raise SystemExit("La empresa no tiene módulo Contabilidad en el plan activo.")

    db_alias = get_company_db_name(EMPRESA_ID)
    if not db_alias:
        raise SystemExit("No se resolvió alias de BD tenant.")

    set_current_db_name(db_alias)
    try:
        ctx = _descubrir_contexto(db_alias)
        print(
            f"[ctx] bodega={ctx['bodega_id']} fecha={ctx['fecha']} "
            f"forma_pago={ctx['forma_pago_id']} tipo={ctx['tipo_comp']} "
            f"caja={ctx['cuenta_caja']} contra={ctx['cuenta_contra']}"
        )

        if RECIBO_ID:
            recibo = RECIBO_MODEL.objects.using(db_alias).get(pk=int(RECIBO_ID))
            print(
                f"[recibo] existente id={recibo.pk} "
                f"estado_if={recibo.estado_interfaz_contabilidad}"
            )
        else:
            recibo = _crear_recibo(db_alias, ctx)

        _preparar_tercero_centro_costo(db_alias, recibo)

        correlation_id = f"pos-{TIPO_RECIBO_POS}-{recibo.pk}"
        ct_filter = {FK_CT: recibo.pk}
        ct_previo = DocumentoCt.objects.using(db_alias).filter(**ct_filter).first()
        existing = (
            EventoCola.objects.using(db_alias)
            .filter(tenant_id=EMPRESA_ID, correlation_id=correlation_id)
            .order_by("-id")
            .first()
        )

        ya_procesado = (
            ct_previo is not None
            and recibo.estado_interfaz_contabilidad
            == int(EstadoInterfazContabilidadChoices.INTERFAZADO)
        )
        ya_encolado = (
            existing is not None
            or recibo.estado_interfaz_contabilidad
            == int(EstadoInterfazContabilidadChoices.EN_PROCESO)
        )

        if ya_procesado:
            print(f"[encolar] ya interfazado DocumentoCt={ct_previo.pk}")
        elif ya_encolado:
            print(
                f"[encolar] evento ya publicado "
                f"(evento_cola={getattr(existing, 'pk', None)}, "
                f"estado_if={recibo.estado_interfaz_contabilidad})"
            )
        else:
            if recibo.estado_interfaz_contabilidad != int(
                EstadoInterfazContabilidadChoices.EN_PROCESO
            ):
                with connections[db_alias].cursor() as c:
                    c.execute(
                        f"""
                        UPDATE {TABLA_RECIBO}
                        SET estado_interfaz_contabilidad = 0
                        WHERE id = %s AND estado_interfaz_contabilidad <> 1
                        """,
                        [recibo.pk],
                    )
                recibo.refresh_from_db(
                    using=db_alias, fields=["estado_interfaz_contabilidad"]
                )

            callbacks: list = []
            original_on_commit = transaction.on_commit
            user_ns = SimpleNamespace(empresa_id=EMPRESA_ID, is_authenticated=True)

            def _capture_on_commit(func, using=None):
                callbacks.append(func)

            transaction.on_commit = _capture_on_commit  # type: ignore[method-assign]
            try:
                with transaction.atomic(using=db_alias):
                    out = PosReciboInterfazContabilidadService.encolar_si_aplica(
                        user_ns, recibo
                    )
            finally:
                transaction.on_commit = original_on_commit  # type: ignore[method-assign]

            print("[encolar]", out)
            if not out.get("encolado"):
                raise SystemExit(f"No se encoló: {out}")
            for cb in callbacks:
                cb()
            print(f"[on_commit] ejecutados {len(callbacks)} callback(s)")

        procesados = _consumir_eventos()
        print(f"[consumidor] mensajes procesados: {procesados}")

        recibo.refresh_from_db(using=db_alias, fields=["estado_interfaz_contabilidad"])
        eventos = list(
            EventoCola.objects.using(db_alias)
            .filter(correlation_id=correlation_id)
            .order_by("-id")
            .values("id", "estado", "ultimo_error", "correlation_id")[:3]
        )
        ct = DocumentoCt.objects.using(db_alias).filter(**ct_filter).first()
        lineas = []
        if ct:
            lineas = list(
                DocumentoCtItem.objects.using(db_alias)
                .filter(documento_id=ct.pk)
                .order_by("id")
                .values_list("debito_credito", "valor_movimiento", "cuenta_contable_id")
            )

        print("[eventos]", eventos)
        print(
            f"[resultado] recibo.estado_interfaz_contabilidad="
            f"{recibo.estado_interfaz_contabilidad}"
        )
        print(f"[resultado] DocumentoCt id={ct.pk if ct else None}")
        print(f"[resultado] lineas={lineas}")

        if ct is None or recibo.estado_interfaz_contabilidad != int(
            EstadoInterfazContabilidadChoices.INTERFAZADO
        ):
            err = eventos[0]["ultimo_error"] if eventos else "sin evento"
            raise SystemExit(f"Prueba fallida: {err}")

        total_d = sum(Decimal(str(l[1])) for l in lineas if l[0] == "D")
        total_c = sum(Decimal(str(l[1])) for l in lineas if l[0] == "C")
        if total_d != total_c:
            raise SystemExit(f"Asiento descuadrado D={total_d} C={total_c}")

        if len(lineas) == 2:
            nat_caja, nat_contra = lineas[0][0], lineas[1][0]
            if nat_caja != NAT_CAJA_ESPERADA or nat_contra != NAT_CONTRA_ESPERADA:
                print(
                    f"[aviso] naturalezas {nat_caja}/{nat_contra} "
                    f"(esperado caja={NAT_CAJA_ESPERADA} contra={NAT_CONTRA_ESPERADA})"
                )

        print("=== PRUEBA OK ===")
        print(f"TIPO={TIPO} RECIBO_ID={recibo.pk} DOCUMENTO_CT_ID={ct.pk}")
    finally:
        clear_current_db_name()


if __name__ == "__main__":
    main()
