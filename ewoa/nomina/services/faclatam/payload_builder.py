"""
Construye JSON FacLatam desde modelos de nómina EWO.
"""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from typing import Any, Dict, Optional

from django.utils import timezone
from django.utils.translation import gettext as _

from ewoa.core.services.company_db_resolver import (
    faclatam_municipality_id_ciudad,
    get_empresa_from_default,
)
from ewoa.nomina.models import (
    ContratoEmpleado,
    EstadoContratoChoices,
    NominaDetalle,
    NominaElectronica,
    TipoDocumentoNelChoices,
)
from ewoa.nomina.models.contrato import TipoSalarioChoices
from ewoa.nomina.services.faclatam.ausencias_faclatam import (
    volcar_ausencias_y_bonos_en_accrued,
    volcar_sindicatos_en_deductions,
)
from ewoa.nomina.services.faclatam.concepto_mapper import acumular_conceptos
from ewoa.nomina.services.faclatam.conceptos_extra_faclatam import (
    volcar_deducciones_extra_en_deductions,
    volcar_devengos_extra_en_accrued,
)
from ewoa.nomina.services.faclatam.conceptos_ipc_faclatam import (
    volcar_ipc_restante_en_accrued,
    volcar_ipc_restante_en_deductions,
)
from ewoa.nomina.services.faclatam.constants import (
    NOTA_ELIMINACION,
    NOTA_REEMPLAZO,
    PERIODOS_MES_EWO_A_FACLATAM,
    TYPE_DOC_NOMINA_AJUSTE,
    TYPE_DOC_NOMINA_INDIVIDUAL,
)
from ewoa.nomina.services.faclatam.devengos_faclatam import (
    volcar_devengos_especiales_en_accrued,
)
from ewoa.nomina.services.faclatam.formato import formatear_numero_2dec
from ewoa.nomina.services.faclatam.hora_extra_faclatam import (
    volcar_horas_extra_en_accrued,
)


class NominaFaclatamPayloadBuilder:
    """
    Traduce NominaElectronica + detalle a payload Apidian payroll.
    """

    def __init__(self, *, company_id: int, using_db: Optional[str] = None):
        self.company_id = company_id
        self.using_db = using_db

    def build(self, doc: NominaElectronica) -> Dict[str, Any]:
        qs = NominaDetalle.objects
        if self.using_db:
            qs = qs.using(self.using_db)
        detalle = (
            qs.select_related(
                "encabezado__tipo_nomina",
                "empleado__tipo_identificacion",
                "empleado__ciudad_residencia",
            )
            .prefetch_related("conceptos_calculados")
            .get(pk=doc.detalle_id)
        )
        contrato = self._contrato_vigente(detalle.empleado_id)
        if contrato is None:
            raise ValueError(
                _("Empleado %(empleado_id)s: sin contrato activo para NEL")
                % {"empleado_id": detalle.empleado_id}
            )
        acc = acumular_conceptos(detalle.conceptos_calculados.all())
        if acc.codigos_sin_mapeo:
            codigos = ", ".join(sorted(set(acc.codigos_sin_mapeo)))
            raise ValueError(
                _("Conceptos sin mapeo FacLatam: %(codigos)s") % {"codigos": codigos}
            )
        data: Dict[str, Any] = {
            "type_document_id": self._type_document_id(doc),
            "prefix": doc.prefijo,
            "consecutive": doc.numero,
            "payroll_period_id": self._payroll_period_id(
                detalle.encabezado.tipo_nomina.numero_periodos_mes
            ),
        }
        data.update(self._establishment())
        es_eliminacion = doc.tipo_documento == TipoDocumentoNelChoices.NOTA_ELIMINACION
        if doc.tipo_documento != TipoDocumentoNelChoices.SOPORTE:
            data["type_note"] = NOTA_ELIMINACION if es_eliminacion else NOTA_REEMPLAZO
            data["predecessor"] = self._predecessor(doc)
        if es_eliminacion:
            data["period"] = self._period_from_referencia(doc)
            return data
        if doc.tipo_documento == TipoDocumentoNelChoices.NOTA_REEMPLAZO:
            data["period"] = self._period(detalle, contrato)
        else:
            data["period"] = self._period(detalle, contrato)
        data["worker_code"] = detalle.empleado.identificacion
        data["worker"] = self._worker(detalle, contrato)
        data["payment"] = self._payment(contrato)
        data["payment_dates"] = self._payment_dates(detalle)
        data["accrued"] = self._accrued(detalle, acc)
        data["deductions"] = self._deductions(detalle, acc)
        return data

    def _type_document_id(self, doc: NominaElectronica) -> int:
        if doc.tipo_documento == TipoDocumentoNelChoices.SOPORTE:
            return TYPE_DOC_NOMINA_INDIVIDUAL
        return TYPE_DOC_NOMINA_AJUSTE

    @staticmethod
    def _ciudad_id_sin_fk(empresa) -> Optional[int]:
        """
        ``ciudad_id`` sin disparar FK ``ciudad`` hacia BD tenant.
        """
        ciudad_id = getattr(empresa, "ciudad_id", None)
        if ciudad_id is not None:
            return int(ciudad_id)
        if hasattr(empresa, "_state"):
            cached = empresa._state.fields_cache.get("ciudad")
            if cached is not None:
                return int(cached.pk)
        return None

    def _establishment(self) -> Dict[str, Any]:
        empresa = get_empresa_from_default(self.company_id)
        if empresa is None:
            raise ValueError(_("No se encontró empresa emisora para NEL"))
        municipio = self._municipio_desde_ciudad_id(
            self._ciudad_id_sin_fk(empresa),
            etiqueta="emisor",
        )
        return {
            "establishment_name": empresa.razon_social,
            "establishment_address": empresa.direccion or "",
            "establishment_phone": empresa.telefono or "",
            "establishment_municipality": municipio,
            "establishment_email": empresa.email or "",
        }

    def _municipio_desde_ciudad_id(
        self, ciudad_id: Optional[int], *, etiqueta: str
    ) -> int:
        municipio = faclatam_municipality_id_ciudad(
            ciudad_id,
            using_db=self.using_db,
        )
        if municipio is None:
            msg = _("Ciudad %(codigo)s sin faclatam_id (establecimiento o trabajador)")
            raise ValueError(msg % {"codigo": f"{etiqueta} id={ciudad_id}"})
        return municipio

    @staticmethod
    def _payroll_period_id(numero_periodos_mes: int) -> str:
        pid = PERIODOS_MES_EWO_A_FACLATAM.get(int(numero_periodos_mes))
        if not pid:
            raise ValueError(
                _("Tipo nómina periodos/mes=%(n)s sin mapeo DIAN")
                % {"n": numero_periodos_mes}
            )
        return pid

    def _contrato_vigente(self, empleado_id: int) -> Optional[ContratoEmpleado]:
        qs = ContratoEmpleado.objects.filter(
            empleado_id=empleado_id,
            estado_contrato=EstadoContratoChoices.ACTIVO,
        ).select_related(
            "tipo_contrato",
            "tipo_cotizante",
            "sub_tipo_cotizante",
            "ciudad_laboral",
            "banco",
            "medio_pago",
            "forma_pago",
        )
        if self.using_db:
            qs = qs.using(self.using_db)
        return qs.order_by("-fecha_ingreso").first()

    def _period(self, detalle, contrato) -> Dict[str, Any]:
        enc = detalle.encabezado
        dias = detalle.dias_netos or Decimal("0")
        period = {
            "admision_date": contrato.fecha_ingreso.isoformat(),
            "settlement_start_date": enc.fecha_inicio.isoformat(),
            "settlement_end_date": enc.fecha_fin.isoformat(),
            "worked_time": str(int(dias)) if dias else "0",
            "issue_date": timezone.localdate().isoformat(),
        }
        if contrato.fecha_retiro:
            period["retirement_date"] = contrato.fecha_retiro.isoformat()
        return period

    def _period_from_referencia(self, doc: NominaElectronica) -> Dict[str, Any]:
        ref = doc.referencia
        if ref is None:
            raise ValueError(_("Nota de eliminación sin documento referenciado"))
        payload = ref.request_object
        if payload:
            try:
                parsed = json.loads(payload)
                period = parsed.get("period")
                if period:
                    return period
            except json.JSONDecodeError:
                pass
        detalle = ref.detalle
        contrato = self._contrato_vigente(detalle.empleado_id)
        if contrato is None:
            raise ValueError(_("Contrato no disponible en documento referenciado"))
        return self._period(detalle, contrato)

    @staticmethod
    def _predecessor(doc: NominaElectronica) -> Dict[str, Any]:
        ref = doc.referencia
        if ref is None:
            raise ValueError(_("Nota sin documento referenciado"))
        if not ref.cune:
            raise ValueError(_("Documento referenciado sin CUNE"))
        issue = ref.enviado_en.date() if ref.enviado_en else date.today()
        return {
            "predecessor_number": ref.numero,
            "predecessor_cune": ref.cune,
            "predecessor_issue_date": issue.isoformat(),
        }

    def _worker(self, detalle, contrato) -> Dict[str, Any]:
        emp = detalle.empleado
        lab_id = contrato.ciudad_laboral_id or emp.ciudad_residencia_id
        municipio = self._municipio_desde_ciudad_id(lab_id, etiqueta="trabajador")
        tipo_cot = (contrato.tipo_cotizante.codigo or "").strip()
        sub = contrato.sub_tipo_cotizante
        sub_cod = (sub.codigo if sub else "00").strip()
        return {
            "type_worker_id": self._map_tipo_cotizante(tipo_cot),
            "sub_type_worker_id": self._map_subtipo_cotizante(sub_cod),
            "payroll_type_document_identification_id": (
                self._map_tipo_identificacion(emp.tipo_identificacion.codigo_dian)
            ),
            "municipality_id": municipio,
            "type_contract_id": str(contrato.tipo_contrato.tipo_duracion or 0),
            "high_risk_pension": False,
            "identification_number": emp.identificacion,
            "surname": emp.apellido1,
            "second_surname": emp.apellido2 or "",
            "first_name": " ".join(p for p in (emp.nombre1, emp.nombre2) if p).strip(),
            "address": emp.direccion or "",
            "integral_salarary": (contrato.tipo_salario == TipoSalarioChoices.INTEGRAL),
            "salary": formatear_numero_2dec(contrato.salario_basico),
        }

    @staticmethod
    def _map_tipo_cotizante(codigo: str) -> str:
        tabla = {
            "01": "1",
            "02": "2",
            "04": "3",
            "12": "4",
            "18": "5",
            "19": "6",
            "21": "7",
            "22": "8",
            "23": "9",
            "30": "10",
            "31": "11",
            "47": "12",
            "51": "13",
            "54": "14",
            "56": "15",
            "58": "16",
        }
        if codigo not in tabla:
            raise ValueError(
                _("Tipo cotizante no mapeado: %(codigo)s") % {"codigo": codigo}
            )
        return tabla[codigo]

    @staticmethod
    def _map_subtipo_cotizante(codigo: str) -> str:
        tabla = {
            "00": "1",
            "01": "2",
            "02": "3",
            "03": "4",
            "04": "5",
            "12": "6",
            "16": "7",
            "18": "8",
            "19": "9",
            "20": "10",
            "21": "11",
        }
        if codigo not in tabla:
            raise ValueError(
                _("Subtipo cotizante no mapeado: %(codigo)s") % {"codigo": codigo}
            )
        return tabla[codigo]

    @staticmethod
    def _map_tipo_identificacion(codigo_dian: str) -> str:
        codigo = (codigo_dian or "").strip()
        tabla = {
            "11": "1",
            "12": "2",
            "13": "3",
            "21": "4",
            "22": "5",
            "31": "6",
            "41": "7",
            "42": "8",
            "47": "9",
            "48": "10",
            "50": "11",
            "91": "12",
        }
        if codigo not in tabla:
            raise ValueError(
                _("Tipo identificación DIAN no mapeado: %(codigo)s")
                % {"codigo": codigo}
            )
        return tabla[codigo]

    @staticmethod
    def _payment(contrato: ContratoEmpleado) -> Dict[str, Any]:
        medio = contrato.medio_pago
        if medio is None:
            raise ValueError(_("Contrato sin medio de pago DIAN"))
        banco = contrato.banco.descripcion if contrato.banco else ""
        return {
            "payment_method_id": str(medio.faclatam_id),
            "bank_name": banco,
            "account_type": contrato.tipo_cuenta or "A",
            "account_number": contrato.cuenta_bancaria or "",
        }

    @staticmethod
    def _payment_dates(detalle) -> list:
        fp = detalle.encabezado.fecha_pago
        if fp:
            return [{"payment_date": fp.isoformat()}]
        return [{"payment_date": detalle.encabezado.fecha_fin.isoformat()}]

    @staticmethod
    def _accrued(detalle, acc) -> Dict[str, Any]:
        dias = acc.dias_trabajados or detalle.dias_netos or Decimal("0")
        devengado = detalle.devengado_salarial or acc.sueldo_trabajado
        data = {
            "worked_days": str(int(dias)) if dias else "0",
            "salary": formatear_numero_2dec(acc.sueldo_trabajado or devengado),
            "accrued_total": formatear_numero_2dec(devengado),
        }
        if acc.auxilio_transporte:
            data["transportation_allowance"] = formatear_numero_2dec(
                acc.auxilio_transporte
            )
        volcar_horas_extra_en_accrued(data, acc.horas_extra_faclatam)
        volcar_devengos_especiales_en_accrued(
            data,
            cesantias_pago=acc.cesantias_pago,
            cesantias_intereses=acc.cesantias_intereses,
            cesantias_pct=acc.cesantias_pct,
            prima_items=acc.prima_items,
            vacaciones_comunes=acc.vacaciones_comunes,
            vacaciones_compensadas=acc.vacaciones_compensadas,
        )
        volcar_ausencias_y_bonos_en_accrued(
            data,
            work_disabilities=acc.work_disabilities,
            maternity_leave=acc.maternity_leave,
            paid_leave=acc.paid_leave,
            non_paid_leave=acc.non_paid_leave,
            bonuses=acc.bonuses,
        )
        volcar_devengos_extra_en_accrued(
            data,
            commissions=acc.commissions,
            epctv=acc.epctv,
            compensacion_ordinaria=acc.compensacion_ordinaria,
            compensacion_extraordinaria=acc.compensacion_extraordinaria,
            other_concepts=acc.other_concepts,
            advances=acc.advances,
            endowment=acc.endowment,
            withdrawal_bonus=acc.withdrawal_bonus,
            third_party_payments=acc.third_party_payments_dev,
        )
        volcar_ipc_restante_en_accrued(
            data,
            auxilio_salarial=acc.auxilio_salarial,
            auxilio_no_salarial=acc.auxilio_no_salarial,
            bonificacion_salarial=acc.bonificacion_salarial,
            bonificacion_no_salarial=acc.bonificacion_no_salarial,
            legal_strike_days=acc.legal_strike_days,
            sustenance_support=acc.sustenance_support,
            telecommuting=acc.telecommuting,
        )
        return data

    @staticmethod
    def _deductions(detalle, acc) -> Dict[str, Any]:
        total = Decimal("0")
        for val in (
            acc.salud_empleado,
            acc.pension_empleado,
            acc.fsp,
            acc.retefuente,
        ):
            total += val
        for item in acc.labor_unions:
            total += Decimal(str(item.get("deduction") or 0))
        total += acc.sanctions_public + acc.sanctions_private
        for item in acc.payroll_orders:
            total += Decimal(str(item.get("deduction") or 0))
        for item in acc.other_deductions:
            total += Decimal(str(item.get("other_deduction") or 0))
        for item in acc.third_party_deductions:
            total += Decimal(str(item.get("third_party_payment") or 0))
        total += acc.voluntary_pension + acc.afc + acc.cooperative
        total += acc.tax_liens + acc.supplementary_plan + acc.education
        total += acc.debt
        total -= acc.refund
        for item in acc.anticipos_deducidos:
            total += Decimal(str(item.get("advance") or 0))
        data: Dict[str, Any] = {
            "deductions_total": formatear_numero_2dec(total),
        }
        if acc.salud_empleado:
            data["eps_type_law_deductions_id"] = "4"
            data["eps_deduction"] = formatear_numero_2dec(acc.salud_empleado)
        if acc.pension_empleado:
            data["pension_type_law_deductions_id"] = "5"
            data["pension_deduction"] = formatear_numero_2dec(acc.pension_empleado)
        if acc.fsp:
            data["fondossp_type_law_deductions_id"] = "9"
            data["fondosp_deduction_SP"] = formatear_numero_2dec(acc.fsp)
        if acc.retefuente:
            data["withholding_at_source"] = formatear_numero_2dec(acc.retefuente)
        volcar_sindicatos_en_deductions(data, acc.labor_unions)
        volcar_deducciones_extra_en_deductions(
            data,
            sanctions_public=acc.sanctions_public,
            sanctions_private=acc.sanctions_private,
            payroll_orders=acc.payroll_orders,
            other_deductions=acc.other_deductions,
            third_party_deductions=acc.third_party_deductions,
        )
        volcar_ipc_restante_en_deductions(
            data,
            voluntary_pension=acc.voluntary_pension,
            afc=acc.afc,
            cooperative=acc.cooperative,
            tax_liens=acc.tax_liens,
            supplementary_plan=acc.supplementary_plan,
            education=acc.education,
            debt=acc.debt,
            refund=acc.refund,
            anticipos_deducidos=acc.anticipos_deducidos,
        )
        return data
