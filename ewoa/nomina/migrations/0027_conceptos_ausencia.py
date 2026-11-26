from django.db import migrations


def _asegurar_ausencias(apps, schema_editor):
    concepto = apps.get_model("nomina", "NominaConcepto")
    filas = (
        (
            "INCAPACIDAD_COMUN",
            "Incapacidad común",
            "Pago por incapacidad de origen común",
            True,
            True,
            True,
            True,
            True,
        ),
        (
            "INCAPACIDAD_LABORAL",
            "Incapacidad profesional / laboral",
            "Pago por incapacidad profesional o laboral",
            True,
            True,
            True,
            True,
            True,
        ),
        (
            "LICENCIA_MATERNIDAD",
            "Licencia de maternidad / paternidad",
            "Pago por licencia de maternidad o paternidad",
            True,
            True,
            True,
            True,
            True,
        ),
        (
            "VACACIONES",
            "Vacaciones",
            "Pago de vacaciones disfrutadas en el período",
            True,
            True,
            False,
            False,
            False,
        ),
        (
            "LICENCIA_REMUNERADA",
            "Licencia remunerada",
            "Licencia remunerada autorizada",
            True,
            True,
            True,
            True,
            True,
        ),
        (
            "LICENCIA_NO_REMUNERADA",
            "Licencia no remunerada",
            "Licencia no remunerada (días sin pago)",
            False,
            False,
            False,
            False,
            False,
        ),
    )
    for codigo, nombre, descripcion, salarial, ibc, ces, prima, vac in filas:
        concepto.objects.update_or_create(
            codigo=codigo,
            defaults={
                "nombre": nombre,
                "descripcion": descripcion,
                "tipo": "devengo",
                "clase": "empleado",
                "salarial": salarial,
                "afecta_ibc": ibc,
                "afecta_cesantias": ces,
                "afecta_prima": prima,
                "afecta_vacaciones": vac,
                "tipo_valor": "cantidad",
                "es_sistema": True,
                "emite_d2": False,
                "activo": True,
            },
        )


class Migration(migrations.Migration):
    dependencies = [
        (
            "nomina",
            "0026_alter_liquidacioncontrato_valor_indemnizacion_and_more",
        ),
    ]

    operations = [
        migrations.RunPython(_asegurar_ausencias, migrations.RunPython.noop),
    ]
