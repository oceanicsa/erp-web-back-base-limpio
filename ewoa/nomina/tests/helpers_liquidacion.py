"""Catálogos mínimos para liquidar un empleado en tests D2."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from ewoa.contabilidad.models.uvt import Uvt
from ewoa.nomina.models import (
    DiaFestivo,
    NominaConcepto,
    TablaRangoLey,
    TipoNovedadPila,
    ValorLey,
)

FECHA_LEY_2026 = date(2026, 1, 1)

CONCEPTOS_D2 = (
    ("SALARIO", "Salario", "devengo", True, True, True),
    ("AUX_TRANSPORTE", "Auxilio de transporte", "devengo", False, False, True),
    ("SALUD_EMP", "Salud empleado", "deduccion", False, False, True),
    ("PENSION_EMP", "Pensión empleado", "deduccion", False, False, True),
    ("FSP", "Fondo de solidaridad pensional", "deduccion", False, False, True),
    ("RETEFUENTE", "Retención en la fuente", "deduccion", False, False, True),
    ("PRESTAMO", "Descuento por préstamo", "deduccion", False, False, True),
    ("EMBARGO", "Embargo", "deduccion", False, False, True),
)

CONCEPTOS_EMPLEADOR = (
    ("SALUD_PAT", "Salud empleador"),
    ("PENSION_PAT", "Pensión empleador"),
    ("ARL", "ARL"),
    ("SENA", "SENA"),
    ("ICBF", "ICBF"),
    ("CCF", "Caja de compensación"),
)

CONCEPTOS_PROVISION = (
    ("CESANTIAS", "Cesantías"),
    ("INT_CESANTIAS", "Intereses de cesantías"),
    ("PRIMA", "Prima"),
    ("VACACIONES_PROV", "Vacaciones"),
)

RETENCION_RANGOS_2026 = (
    (Decimal("0"), Decimal("0")),
    (Decimal("95"), Decimal("19")),
    (Decimal("150"), Decimal("28")),
    (Decimal("360"), Decimal("33")),
    (Decimal("640"), Decimal("35")),
    (Decimal("945"), Decimal("37")),
    (Decimal("2300"), Decimal("39")),
)

FSP_RANGOS_2026 = (
    (Decimal("4"), Decimal("1.0")),
    (Decimal("16"), Decimal("1.2")),
    (Decimal("17"), Decimal("1.4")),
    (Decimal("18"), Decimal("1.6")),
    (Decimal("19"), Decimal("1.8")),
    (Decimal("20"), Decimal("2.0")),
)


def seed_valores_ley(
    *,
    smlv: Decimal = Decimal("1423500"),
    auxilio: Decimal = Decimal("200000"),
    fecha: date = FECHA_LEY_2026,
) -> None:
    valores = [
        (ValorLey.Codigo.SMLV, smlv),
        (ValorLey.Codigo.PCT_SALUD_EMPLEADO, Decimal("4")),
        (ValorLey.Codigo.PCT_PENSION_EMPLEADO, Decimal("4")),
        (ValorLey.Codigo.AUXILIO_TRANSPORTE, auxilio),
        (ValorLey.Codigo.TOPE_AUXILIO_SMMLV, Decimal("2")),
        (ValorLey.Codigo.TOPE_IBC_MIN_SMMLV, Decimal("1")),
        (ValorLey.Codigo.TOPE_IBC_MAX_SMMLV, Decimal("25")),
        (ValorLey.Codigo.PCT_INTEGRAL_IBC, Decimal("70")),
        (ValorLey.Codigo.PCT_SALUD_EMPLEADOR, Decimal("8.5")),
        (ValorLey.Codigo.PCT_PENSION_EMPLEADOR, Decimal("12")),
        (ValorLey.Codigo.PCT_SENA, Decimal("2")),
        (ValorLey.Codigo.PCT_ICBF, Decimal("3")),
        (ValorLey.Codigo.PCT_CCF, Decimal("4")),
        (ValorLey.Codigo.TOPE_EMBARGO_FRACCION, Decimal("0.4")),
        (ValorLey.Codigo.PCT_CESANTIAS, Decimal("8.33")),
        (ValorLey.Codigo.PCT_INT_CESANTIAS, Decimal("1")),
        (ValorLey.Codigo.PCT_PRIMA, Decimal("8.33")),
        (ValorLey.Codigo.PCT_VACACIONES, Decimal("4.16")),
        (ValorLey.Codigo.PCT_APOYO_LECTIVA, Decimal("75")),
    ]
    for codigo, valor in valores:
        ValorLey.objects.update_or_create(
            codigo=codigo,
            fecha=fecha,
            defaults={"valor": valor, "activo": True},
        )
    ValorLey.objects.update_or_create(
        codigo=ValorLey.Codigo.JORNADA_SEMANAL_HORAS,
        fecha=fecha,
        defaults={"valor": Decimal("42"), "activo": True},
    )
    ValorLey.objects.update_or_create(
        codigo=ValorLey.Codigo.RECARGO_DOMINICAL,
        fecha=fecha,
        defaults={"valor": Decimal("75"), "activo": True},
    )


_MARCAS_CONCEPTO = {
    "SALARIO": (True, True, True),
    "AUX_TRANSPORTE": (True, True, False),
}


def seed_conceptos_d2() -> None:
    for codigo, nombre, tipo, salarial, ibc, emite_d2 in CONCEPTOS_D2:
        ces, prima, vac = _MARCAS_CONCEPTO.get(codigo, (False, False, False))
        NominaConcepto.objects.update_or_create(
            codigo=codigo,
            defaults={
                "nombre": nombre,
                "descripcion": nombre,
                "tipo": tipo,
                "clase": NominaConcepto.Clase.EMPLEADO,
                "salarial": salarial,
                "afecta_ibc": ibc,
                "afecta_cesantias": ces,
                "afecta_prima": prima,
                "afecta_vacaciones": vac,
                "tipo_valor": NominaConcepto.TipoValor.AUTOMATICO,
                "es_sistema": True,
                "emite_d2": emite_d2,
                "activo": True,
            },
        )
    for codigo, nombre in CONCEPTOS_EMPLEADOR:
        NominaConcepto.objects.update_or_create(
            codigo=codigo,
            defaults={
                "nombre": nombre,
                "tipo": NominaConcepto.Tipo.APORTE,
                "clase": NominaConcepto.Clase.EMPLEADOR,
                "tipo_valor": NominaConcepto.TipoValor.AUTOMATICO,
                "es_sistema": True,
                "emite_d2": False,
                "activo": True,
            },
        )
    for codigo, nombre in CONCEPTOS_PROVISION:
        NominaConcepto.objects.update_or_create(
            codigo=codigo,
            defaults={
                "nombre": nombre,
                "tipo": NominaConcepto.Tipo.PROVISION,
                "clase": NominaConcepto.Clase.PROVISION,
                "tipo_valor": NominaConcepto.TipoValor.AUTOMATICO,
                "es_sistema": True,
                "emite_d2": False,
                "activo": True,
            },
        )


def seed_uvt(*, anio: int = 2026, valor: Decimal = Decimal("52374")) -> None:
    Uvt.objects.update_or_create(anio=anio, defaults={"valor": valor})


def seed_retencion(*, fecha: date = FECHA_LEY_2026) -> None:
    for cant, pct in RETENCION_RANGOS_2026:
        TablaRangoLey.objects.update_or_create(
            codigo=TablaRangoLey.Codigo.RETENCION,
            fecha=fecha,
            cant_smmlv=cant,
            defaults={"porcentaje": pct, "activo": True},
        )


def seed_fsp(*, fecha: date = FECHA_LEY_2026) -> None:
    for cant, pct in FSP_RANGOS_2026:
        TablaRangoLey.objects.update_or_create(
            codigo=TablaRangoLey.Codigo.FSP,
            fecha=fecha,
            cant_smmlv=cant,
            defaults={"porcentaje": pct, "activo": True},
        )


def seed_festivo(fecha: date, descripcion: str = "Festivo de prueba") -> DiaFestivo:
    festivo, _ = DiaFestivo.objects.update_or_create(
        fecha=fecha,
        defaults={"descripcion": descripcion, "activo": True},
    )
    return festivo


def seed_conceptos_novedades_d3() -> None:
    NominaConcepto.objects.update_or_create(
        codigo="HEDO",
        defaults={
            "nombre": "Hora Extra Diurna Ordinaria",
            "tipo": NominaConcepto.Tipo.DEVENGO,
            "clase": NominaConcepto.Clase.EMPLEADO,
            "salarial": True,
            "afecta_ibc": True,
            "tipo_valor": NominaConcepto.TipoValor.CANTIDAD,
            "recargo_pct": Decimal("25"),
            "es_sistema": True,
            "emite_d2": False,
            "activo": True,
        },
    )
    NominaConcepto.objects.update_or_create(
        codigo="BONO_MANUAL",
        defaults={
            "nombre": "Bono manual test",
            "tipo": NominaConcepto.Tipo.DEVENGO,
            "clase": NominaConcepto.Clase.EMPLEADO,
            "salarial": True,
            "afecta_ibc": True,
            "tipo_valor": NominaConcepto.TipoValor.MANUAL,
            "es_sistema": False,
            "emite_d2": False,
            "activo": True,
        },
    )
    NominaConcepto.objects.update_or_create(
        codigo="DED_MANUAL",
        defaults={
            "nombre": "Deducción manual test",
            "tipo": NominaConcepto.Tipo.DEDUCCION,
            "clase": NominaConcepto.Clase.EMPLEADO,
            "salarial": False,
            "afecta_ibc": False,
            "tipo_valor": NominaConcepto.TipoValor.MANUAL,
            "es_sistema": False,
            "emite_d2": False,
            "activo": True,
        },
    )


def seed_conceptos_vacaciones() -> None:
    for codigo, nombre in (
        ("VACACIONES", "Vacaciones"),
        ("VACACIONES_DINERO", "Vacaciones en dinero"),
    ):
        NominaConcepto.objects.update_or_create(
            codigo=codigo,
            defaults={
                "nombre": nombre,
                "descripcion": nombre,
                "tipo": NominaConcepto.Tipo.DEVENGO,
                "clase": NominaConcepto.Clase.EMPLEADO,
                "salarial": True,
                "afecta_ibc": True,
                "tipo_valor": NominaConcepto.TipoValor.CANTIDAD,
                "es_sistema": True,
                "activo": True,
            },
        )
    for codigo, descripcion in (
        ("VAC", "Vacaciones disfrutadas"),
        ("INC", "Incapacidad de origen común"),
        ("IRL", "Incapacidad de origen laboral"),
        ("LMA", "Licencia de maternidad o paternidad"),
    ):
        TipoNovedadPila.objects.update_or_create(
            codigo=codigo,
            defaults={"descripcion": descripcion, "activo": True},
        )


def seed_catalogos_liquidacion(**kwargs) -> None:
    seed_valores_ley(**kwargs)
    seed_conceptos_d2()
    seed_conceptos_novedades_d3()
    seed_fsp()
    seed_uvt()
    seed_retencion()
