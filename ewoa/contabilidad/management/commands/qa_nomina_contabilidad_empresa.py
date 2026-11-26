"""
QA en tenant: reglas mínimas, preview y opcional encolar nómina liquidada.

Uso:
    python manage_prod.py qa_nomina_contabilidad_empresa 13
    python manage_prod.py qa_nomina_contabilidad_empresa 13 --encolar
"""

from __future__ import annotations

from datetime import date

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction

from ewoa.common.models.centro_costo import CentroDeCosto
from ewoa.contabilidad.constants.nomina_contabilidad import (
    BLOQUE_PAR,
    CODIGO_CONTRAPARTIDA_DIFERENCIA,
    TERCERO_EMPLEADO,
    TERCERO_ENTIDAD,
    TERCERO_SEGUN_ASIENTO,
    TIPO_REGLA_CONTRAPARTIDA,
    TIPO_REGLA_DEDUCCION,
)
from ewoa.contabilidad.models.nomina_regla_contable import NominaReglaContable
from ewoa.contabilidad.models.plan_de_cuentas import (
    PlanDeCuentas,
    TipoCuentaChoices,
)
from ewoa.contabilidad.models.tipo_comprobante_consecutivo import (
    TipoComprobanteConsecutivo,
)
from ewoa.contabilidad.services.motor_reglas_contables.nomina_reglas import (
    MotorReglasNomina,
)
from ewoa.contabilidad.services.nomina_contabilidad_catalogo_service import (
    NominaContabilidadCatalogoService,
)
from ewoa.contabilidad.services.nomina_contabilizar_service import (
    NominaContabilizarService,
)
from ewoa.contabilidad.services.tipo_comprobante_nomina_seed_service import (
    asegurar_tipos_comprobante_nomina,
)
from ewoa.core.middleware import clear_current_db_name, set_current_db_name
from ewoa.core.services.company_db_resolver import get_company_db_name
from ewoa.inventory.models.bodega import Bodega
from ewoa.nomina.models.liquidacion import (
    EstadoNominaChoices,
    NominaDetalle,
    NominaEncabezado,
)

User = get_user_model()


def _cuenta_detalle(codigo: str, desc: str) -> PlanDeCuentas:
    obj, _ = PlanDeCuentas.objects.get_or_create(
        cuenta_contable=codigo,
        defaults={
            "descripcion": desc,
            "tipo_cuenta": TipoCuentaChoices.DETALLE,
            "activo": True,
        },
    )
    return obj


def _tercero_modo(bloque: str, tipo_regla: str) -> str:
    if tipo_regla == TIPO_REGLA_CONTRAPARTIDA:
        return TERCERO_SEGUN_ASIENTO
    if tipo_regla == TIPO_REGLA_DEDUCCION or bloque == BLOQUE_PAR:
        return TERCERO_ENTIDAD
    return TERCERO_EMPLEADO


def _naturaleza_default(tipo_regla: str) -> str:
    if tipo_regla in ("deduccion", "provision", "por_pagar"):
        return "C"
    if tipo_regla == TIPO_REGLA_CONTRAPARTIDA:
        return "D"
    return "D"


class Command(BaseCommand):
    help = "QA contabilización nómina en BD de empresa (reglas + preview)."

    def add_arguments(self, parser):
        parser.add_argument("empresa_id", type=int)
        parser.add_argument(
            "--encolar",
            action="store_true",
            help="Encola contabilización del primer encabezado que cuadre.",
        )

    def handle(self, *args, **options):
        empresa_id = options["empresa_id"]
        alias = get_company_db_name(empresa_id)
        if not alias:
            self.stderr.write(self.style.ERROR(f"Empresa {empresa_id} no resuelta"))
            return

        set_current_db_name(alias)
        try:
            self._run(options)
        finally:
            clear_current_db_name()

    def _run(self, options):
        user = User.objects.filter(is_active=True, is_superuser=True).first()
        if user is None:
            user = User.objects.filter(is_active=True).order_by("id").first()
        if user is None:
            self.stderr.write("Sin usuario activo en tenant")
            return

        asegurar_tipos_comprobante_nomina()
        bodega = Bodega.objects.filter(activo=True, prefijo__isnull=False).first()
        if bodega:
            from ewoa.contabilidad.models.tipo_comprobante import TipoComprobante

            for codigo in ("NOM", "PRV", "PAR"):
                tipo = TipoComprobante.objects.filter(codigo=codigo).first()
                if tipo is None:
                    continue
                TipoComprobanteConsecutivo.objects.get_or_create(
                    tipo_comprobante=tipo,
                    bodega=bodega,
                    defaults={"consecutivo": 1},
                )

        c_debe = _cuenta_detalle("51050601", "QA nómina devengo")
        c_haber = _cuenta_detalle("23700501", "QA nómina por pagar")
        c_dif = _cuenta_detalle("51999901", "QA contrapartida nómina")

        ccs = set(
            NominaDetalle.objects.filter(
                encabezado__estado=EstadoNominaChoices.LIQUIDADA,
                centro_costo_id__isnull=False,
            ).values_list("centro_costo_id", flat=True)
        )
        if not ccs:
            cc = CentroDeCosto.objects.filter(activo=True).first()
            if cc:
                ccs = {cc.id}

        creadas = 0
        for cc_id in ccs:
            cc = CentroDeCosto.objects.get(pk=cc_id)
            for esp in NominaContabilidadCatalogoService.reglas_esperadas():
                if esp.codigo_concepto == CODIGO_CONTRAPARTIDA_DIFERENCIA:
                    cuenta = c_dif
                elif esp.tipo_regla in ("provision", "por_pagar", "deduccion"):
                    cuenta = c_haber
                else:
                    cuenta = c_debe
                naturaleza = _naturaleza_default(esp.tipo_regla)
                _, created = NominaReglaContable.objects.update_or_create(
                    centro_costo=cc,
                    bloque=esp.bloque,
                    codigo_concepto=esp.codigo_concepto,
                    tipo_regla=esp.tipo_regla,
                    defaults={
                        "nomina_concepto_id": esp.nomina_concepto_id,
                        "cuenta_contable": cuenta,
                        "naturaleza": naturaleza,
                        "tercero_modo": _tercero_modo(esp.bloque, esp.tipo_regla),
                        "activo": True,
                    },
                )
                if created:
                    creadas += 1

        self.stdout.write(
            self.style.SUCCESS(f"Reglas nuevas: {creadas}, CC: {len(ccs)}")
        )

        encabezados = NominaEncabezado.objects.filter(
            estado=EstadoNominaChoices.LIQUIDADA,
        ).order_by("-id")[:10]
        for enc in encabezados:
            motor = MotorReglasNomina.generar(enc)
            pend = len(motor.pendientes)
            bloques = list(motor.bloques.keys())
            self.stdout.write(
                f"Enc {enc.id} {enc.nombre!r}: bloques={bloques} pendientes={pend}"
            )
            try:
                doc = NominaContabilizarService.preview(
                    user,
                    encabezado_ids=[enc.pk],
                    fecha_contable=enc.fecha_fin or date.today(),
                )
                for item in doc.get("documentos", []):
                    self.stdout.write(
                        f"  preview cuadra={item.get('cuadra')} "
                        f"pend={len(item.get('pendientes') or [])}"
                    )
            except Exception as exc:  # pylint: disable=broad-exception-caught
                self.stderr.write(f"  preview error: {exc}")

        if not options["encolar"]:
            return

        for enc in encabezados:
            doc = NominaContabilizarService.preview(
                user,
                encabezado_ids=[enc.pk],
                fecha_contable=enc.fecha_fin or date.today(),
            )
            documentos = doc.get("documentos") or []
            if documentos and all(d.get("cuadra") for d in documentos):
                with transaction.atomic():
                    NominaContabilizarService.encolar(
                        user,
                        encabezado_ids=[enc.pk],
                        fecha_contable=enc.fecha_fin or date.today(),
                    )
                self.stdout.write(
                    self.style.SUCCESS(f"Encolado encabezado {enc.pk}")
                )
                return
        self.stderr.write("Ningún encabezado cuadró para encolar")