"""
Repuebla movimientos de prueba eliminables para probar limpieza masiva (admin).

Uso:
    python manage_prod.py seed_limpieza_movimientos_prueba 12
    python manage_prod.py seed_limpieza_movimientos_prueba 12 --perfil completo
"""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Max

from ewoa.common.models.tercero import Tercero
from ewoa.contabilidad.constants.saldos_contabilidad_importacion_constants import (
    CODIGO_TIPO_COMPROBANTE_SALDOS_INICIALES,
)
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.models.tipo_comprobante import TipoComprobante
from ewoa.core.middleware import clear_current_db_name, set_current_db_name
from ewoa.core.models.evento_cola import EventoCola
from ewoa.core.services.company_db_resolver import get_company_db_name
from ewoa.core.services.limpiar_movimientos_empresa_service import (
    LimpiarMovimientosEmpresaService,
)
from ewoa.cxc.models.recibo import ReciboCaja, ReciboFacturaPagada
from ewoa.cxp.models.egreso_pago import EgresoObligacionPagada, EgresoPago
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.documentos import Documento, EstadoPagoChoices
from ewoa.inventory.models.forma_pago import FormaDePago
from ewoa.inventory.models.tipo_documento import TipoDocumento
from ewoa.pos.models.recibos_ingreso_egreso import PosReciboEgreso, PosReciboIngreso

PERFIL_COMPLETO = {
    "documentos_inventario": 519,
    "documentos_contabilidad": 108,
    "recibos_cxc": 54,
    "egresos_cxp": 16,
    "recibos_pos_ingreso": 13,
    "recibos_pos_egreso": 8,
    "eventos_cola": 141,
}

PERFIL_RAPIDO = {
    "documentos_inventario": 80,
    "documentos_contabilidad": 20,
    "recibos_cxc": 10,
    "egresos_cxp": 5,
    "recibos_pos_ingreso": 3,
    "recibos_pos_egreso": 2,
    "eventos_cola": 20,
}


class Command(BaseCommand):
    help = "Crea movimientos de prueba eliminables para probar limpieza masiva en una empresa."

    def add_arguments(self, parser):
        parser.add_argument("empresa_id", type=int)
        parser.add_argument(
            "--perfil",
            choices=["completo", "rapido"],
            default="completo",
            help="Cantidades a crear (default: completo ≈ 859 registros).",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Solo muestra el preview actual sin insertar datos.",
        )

    def handle(self, *args, **options):
        empresa_id = int(options["empresa_id"])
        perfil = PERFIL_COMPLETO if options["perfil"] == "completo" else PERFIL_RAPIDO
        db_alias = get_company_db_name(empresa_id)
        if not db_alias:
            self.stderr.write(self.style.ERROR(f"Empresa {empresa_id} no encontrada."))
            return

        if options["dry_run"]:
            payload = LimpiarMovimientosEmpresaService.preview(empresa_id)
            self.stdout.write(str(payload))
            return

        set_current_db_name(db_alias)
        try:
            with transaction.atomic(using=db_alias):
                creados = self._seed(empresa_id, perfil, db_alias)
        finally:
            clear_current_db_name()

        preview = LimpiarMovimientosEmpresaService.preview(empresa_id)
        self.stdout.write(self.style.SUCCESS(f"Creados: {creados}"))
        self.stdout.write(self.style.SUCCESS(f"Preview: {preview}"))

    def _seed(self, empresa_id: int, perfil: dict, db_alias: str) -> dict:
        User = get_user_model()
        usuario = User.objects.order_by("id").first()
        if not usuario:
            raise RuntimeError("No hay usuarios en la BD tenant.")

        tipo_doc = (
            TipoDocumento.objects.filter(activo=True, es_documento_electronico=False)
            .order_by("id")
            .first()
        )
        if not tipo_doc:
            raise RuntimeError("No hay tipo de documento no electrónico activo.")

        tercero = Tercero.objects.filter(activo=True).order_by("id").first()
        if not tercero:
            raise RuntimeError("No hay terceros activos.")

        bodega = Bodega.objects.filter(activo=True).order_by("id").first()
        if not bodega:
            raise RuntimeError("No hay bodegas activas.")

        forma_pago = FormaDePago.objects.filter(activo=True).order_by("id").first()
        tipo_ct = (
            TipoComprobante.objects.exclude(
                codigo=CODIGO_TIPO_COMPROBANTE_SALDOS_INICIALES
            )
            .order_by("id")
            .first()
        )
        if not tipo_ct:
            raise RuntimeError("No hay tipo de comprobante contable usable.")

        fecha = date(2026, 4, 10)
        prefijo_inv = "LMP"
        base_num_inv = (
            Documento.objects.filter(
                tipo_de_documento=tipo_doc, prefijo=prefijo_inv
            ).aggregate(m=Max("numero_documento"))["m"]
            or 0
        )
        docs_n = perfil["documentos_inventario"]
        docs_batch: list[Documento] = []
        for i in range(1, docs_n + 1):
            docs_batch.append(
                Documento(
                    tipo_de_documento=tipo_doc,
                    prefijo=prefijo_inv,
                    numero_documento=base_num_inv + i,
                    fecha=fecha,
                    tercero=tercero,
                    forma_de_pago=forma_pago,
                    estado_edicion=0,
                    anulado=False,
                    origen=1,
                    estado_pago=EstadoPagoChoices.SIN_PAGAR,
                    tot_gran_total=Decimal("1000"),
                )
            )
        Documento.objects.bulk_create(docs_batch, batch_size=200)
        doc_ids = list(
            Documento.objects.filter(tipo_de_documento=tipo_doc, prefijo=prefijo_inv)
            .order_by("-id")[:docs_n]
            .values_list("id", flat=True)
        )

        prefijo_ct = "LCT"
        base_num_ct = (
            DocumentoCt.objects.filter(
                tipo_comprobante=tipo_ct, prefijo=prefijo_ct
            ).aggregate(m=Max("numero_documento"))["m"]
            or 0
        )
        ct_n = perfil["documentos_contabilidad"]
        ct_batch = []
        for i in range(1, ct_n + 1):
            ct_batch.append(
                DocumentoCt(
                    tipo_comprobante=tipo_ct,
                    prefijo=prefijo_ct,
                    numero_documento=base_num_ct + i,
                    anio=2026,
                    mes=4,
                    dia=10,
                    fecha_texto="2026-04-10",
                    tercero=tercero,
                    usuario=usuario,
                    anulado=False,
                    estado_edicion=0,
                )
            )
        DocumentoCt.objects.bulk_create(ct_batch, batch_size=200)

        base_recibo = (
            ReciboCaja.objects.filter(bodega=bodega).aggregate(m=Max("numero_recibo"))[
                "m"
            ]
            or 0
        )
        recibos = []
        for i in range(1, perfil["recibos_cxc"] + 1):
            recibos.append(
                ReciboCaja(
                    bodega=bodega,
                    tipo_documento_recibo="recibo",
                    numero_recibo=base_recibo + i,
                    fecha=fecha,
                    tercero=tercero,
                    usuario=usuario,
                )
            )
        ReciboCaja.objects.bulk_create(recibos, batch_size=100)
        recibo_ids = list(
            ReciboCaja.objects.filter(bodega=bodega)
            .order_by("-id")[: perfil["recibos_cxc"]]
            .values_list("id", flat=True)
        )
        facturas = []
        for idx, recibo_id in enumerate(recibo_ids):
            doc_id = doc_ids[idx % len(doc_ids)]
            facturas.append(
                ReciboFacturaPagada(
                    recibo_caja_id=recibo_id,
                    documento_id=doc_id,
                    valor_pagado=Decimal("50"),
                )
            )
        ReciboFacturaPagada.objects.bulk_create(facturas, batch_size=100)

        base_egreso = (
            EgresoPago.objects.filter(bodega=bodega).aggregate(m=Max("numero_egreso"))[
                "m"
            ]
            or 0
        )
        egresos = []
        for i in range(1, perfil["egresos_cxp"] + 1):
            egresos.append(
                EgresoPago(
                    bodega=bodega,
                    tipo_documento_egreso=1,
                    numero_egreso=base_egreso + i,
                    fecha=fecha,
                    tercero=tercero,
                    usuario=usuario,
                )
            )
        EgresoPago.objects.bulk_create(egresos, batch_size=50)
        egreso_ids = list(
            EgresoPago.objects.filter(bodega=bodega)
            .order_by("-id")[: perfil["egresos_cxp"]]
            .values_list("id", flat=True)
        )
        obligaciones = []
        for idx, egreso_id in enumerate(egreso_ids):
            doc_id = doc_ids[(idx + 10) % len(doc_ids)]
            obligaciones.append(
                EgresoObligacionPagada(
                    egreso_pago_id=egreso_id,
                    documento_id=doc_id,
                    valor_pagado=Decimal("75"),
                )
            )
        EgresoObligacionPagada.objects.bulk_create(obligaciones, batch_size=50)

        base_pos_in = (
            PosReciboIngreso.objects.filter(bodega=bodega).aggregate(m=Max("numero"))[
                "m"
            ]
            or 0
        )
        pos_in = [
            PosReciboIngreso(
                bodega=bodega,
                numero=base_pos_in + i,
                fecha=fecha,
                tercero=tercero,
                forma_de_pago=forma_pago,
                valor=Decimal("100"),
                usuario=usuario,
            )
            for i in range(1, perfil["recibos_pos_ingreso"] + 1)
        ]
        PosReciboIngreso.objects.bulk_create(pos_in, batch_size=50)

        base_pos_out = (
            PosReciboEgreso.objects.filter(bodega=bodega).aggregate(m=Max("numero"))[
                "m"
            ]
            or 0
        )
        pos_out = [
            PosReciboEgreso(
                bodega=bodega,
                numero=base_pos_out + i,
                fecha=fecha,
                tercero=tercero,
                forma_de_pago=forma_pago,
                valor=Decimal("50"),
                usuario=usuario,
            )
            for i in range(1, perfil["recibos_pos_egreso"] + 1)
        ]
        PosReciboEgreso.objects.bulk_create(pos_out, batch_size=50)

        eventos = []
        for _ in range(perfil["eventos_cola"]):
            eventos.append(
                EventoCola(
                    dominio="limpieza_prueba",
                    event_type="seed_limpieza_movimientos",
                    tenant_id=empresa_id,
                    correlation_id=uuid.uuid4().hex,
                    stream=f"tenant:{empresa_id}:limpieza_prueba",
                    payload={"seed": True},
                    origen="inventory",
                )
            )
        EventoCola.objects.bulk_create(eventos, batch_size=200)

        return {
            "documentos_inventario": docs_n,
            "documentos_contabilidad": ct_n,
            "recibos_cxc": perfil["recibos_cxc"],
            "egresos_cxp": perfil["egresos_cxp"],
            "recibos_pos_ingreso": perfil["recibos_pos_ingreso"],
            "recibos_pos_egreso": perfil["recibos_pos_egreso"],
            "eventos_cola": perfil["eventos_cola"],
        }
