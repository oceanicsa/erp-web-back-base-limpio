from datetime import date
from decimal import Decimal

from django.db import migrations

_FECHA_ENERO = date(2026, 1, 1)
_FECHA_JULIO = date(2026, 7, 1)
_FECHA_JORNADA = date(2026, 7, 15)
_FECHA_JORNADA_VIEJA = date(2026, 7, 16)
_UVT_2026 = Decimal("52374")

_VALORES = (
    ("SMLV", _FECHA_ENERO, Decimal("1750905")),
    ("PCT_SALUD_EMPLEADO", _FECHA_ENERO, Decimal("4")),
    ("PCT_SALUD_EMPLEADOR", _FECHA_ENERO, Decimal("8.5")),
    ("PCT_PENSION_EMPLEADO", _FECHA_ENERO, Decimal("4")),
    ("PCT_PENSION_EMPLEADOR", _FECHA_ENERO, Decimal("12")),
    ("AUXILIO_TRANSPORTE", _FECHA_ENERO, Decimal("249095")),
    ("RECARGO_HE_DIURNA", _FECHA_ENERO, Decimal("25")),
    ("RECARGO_HE_NOCTURNA", _FECHA_ENERO, Decimal("75")),
    ("RECARGO_DOMINICAL", _FECHA_ENERO, Decimal("80")),
    ("RECARGO_DOMINICAL", _FECHA_JULIO, Decimal("90")),
    ("TOPE_IBC_MIN_SMMLV", _FECHA_ENERO, Decimal("1")),
    ("TOPE_IBC_MAX_SMMLV", _FECHA_ENERO, Decimal("25")),
    ("TOPE_AUXILIO_SMMLV", _FECHA_ENERO, Decimal("2")),
    ("PCT_INTEGRAL_IBC", _FECHA_ENERO, Decimal("70")),
    ("JORNADA_SEMANAL_HORAS", _FECHA_ENERO, Decimal("44")),
    ("JORNADA_SEMANAL_HORAS", _FECHA_JORNADA, Decimal("42")),
    ("PCT_SENA", _FECHA_ENERO, Decimal("2")),
    ("PCT_ICBF", _FECHA_ENERO, Decimal("3")),
    ("PCT_CCF", _FECHA_ENERO, Decimal("4")),
    ("TOPE_EMBARGO_FRACCION", _FECHA_ENERO, Decimal("0.4")),
    ("PCT_CESANTIAS", _FECHA_ENERO, Decimal("8.33")),
    ("PCT_INT_CESANTIAS", _FECHA_ENERO, Decimal("1")),
    ("PCT_PRIMA", _FECHA_ENERO, Decimal("8.33")),
    ("PCT_VACACIONES", _FECHA_ENERO, Decimal("4.16")),
)

_RECARGOS = (
    (
        "HODF",
        Decimal("90"),
        "Recargo 90% por hora ordinaria diurna festiva",
    ),
    (
        "HONF",
        Decimal("125"),
        "Recargo 125% por hora ordinaria nocturna festiva",
    ),
)


def aplicar_valores_ley_2026(apps, schema_editor):
    valor_ley = apps.get_model("nomina", "ValorLey")
    for codigo, fecha, valor in _VALORES:
        valor_ley.objects.update_or_create(
            codigo=codigo,
            fecha=fecha,
            defaults={"valor": valor, "activo": True},
        )
    valor_ley.objects.filter(
        codigo="JORNADA_SEMANAL_HORAS",
        fecha=_FECHA_JORNADA_VIEJA,
    ).delete()
    concepto = apps.get_model("nomina", "NominaConcepto")
    for codigo, recargo, descripcion in _RECARGOS:
        concepto.objects.filter(codigo=codigo, es_sistema=True).update(
            recargo_pct=recargo,
            descripcion=descripcion,
        )
    uvt = apps.get_model("contabilidad", "Uvt")
    if not uvt.objects.filter(anio=2026).exists():
        uvt.objects.create(anio=2026, valor=_UVT_2026)


class Migration(migrations.Migration):

    dependencies = [
        ("nomina", "0032_merge_20261106_1743"),
        ("contabilidad", "0005_uvt"),
    ]

    operations = [
        migrations.RunPython(aplicar_valores_ley_2026, migrations.RunPython.noop),
    ]
