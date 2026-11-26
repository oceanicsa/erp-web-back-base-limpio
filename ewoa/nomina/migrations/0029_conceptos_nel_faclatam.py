from django.db import migrations


def _conceptos_nel_faclatam(apps, schema_editor):
    concepto = apps.get_model("nomina", "NominaConcepto")
    filas = (
        ("CUOTA_SINDICAL", "Cuota sindical", "deduccion", False),
        ("COMISION", "Comisión", "devengo", True),
        ("AUXILIO_SALARIAL", "Auxilio salarial", "devengo", True),
        ("AUXILIO_NO_SALARIAL", "Auxilio no salarial", "devengo", False),
        ("BONIFICACION_S", "Bonificación salarial", "devengo", True),
        ("BONIFICACION_NS", "Bonificación no salarial", "devengo", False),
        ("HUELGA_LEGAL", "Huelga legal", "devengo", False),
        ("APOYO_SOSTENIMIENTO", "Apoyo sostenimiento", "devengo", True),
        ("TELETRABAJO", "Teletrabajo", "devengo", True),
        ("COMPENSACION_ORDINARIA", "Compensación ordinaria", "devengo", True),
        (
            "COMPENSACION_EXTRAORDINARIA",
            "Compensación extraordinaria",
            "devengo",
            True,
        ),
        ("ANTICIPO_NOMINA", "Anticipo nómina", "devengo", True),
        ("DOTACION", "Dotación", "devengo", False),
        ("BONO_RETIRO", "Bono retiro", "devengo", True),
        ("OTRO_CONCEPTO_S", "Otro concepto salarial", "devengo", True),
        ("OTRO_CONCEPTO_NS", "Otro concepto no salarial", "devengo", False),
        ("PAGO_TERCERO_DEV", "Pago a tercero (devengo)", "devengo", False),
        ("EPCTV_PAGO_S", "EPCTV pago salarial", "devengo", True),
        ("EPCTV_PAGO_NS", "EPCTV pago no salarial", "devengo", False),
        ("EPCTV_ALIM_S", "EPCTV alimentación salarial", "devengo", True),
        ("EPCTV_ALIM_NS", "EPCTV alimentación no salarial", "devengo", False),
        ("SANCION_PUBLICA", "Sanción pública", "deduccion", False),
        ("SANCION_PRIVADA", "Sanción privada", "deduccion", False),
        ("LIBRANZA", "Libranza", "deduccion", False),
        ("OTRA_DEDUCCION", "Otra deducción", "deduccion", False),
        ("PAGO_TERCERO_DED", "Pago a tercero (deducción)", "deduccion", False),
        ("PENSION_VOLUNTARIA", "Pensión voluntaria", "deduccion", False),
        ("AFC", "Ahorro AFC", "deduccion", False),
        ("COOPERATIVA", "Cooperativa", "deduccion", False),
        ("EMBARGO_FISCAL", "Embargo fiscal", "deduccion", False),
        ("PLAN_COMPLEMENTARIO", "Plan complementario", "deduccion", False),
        ("EDUCACION", "Educación", "deduccion", False),
        ("DEUDA", "Deuda", "deduccion", False),
        ("REINTEGRO", "Reintegro", "deduccion", False),
        ("ANTICIPO_DEDUCIDO", "Anticipo deducido", "deduccion", False),
    )
    for codigo, nombre, tipo, salarial in filas:
        concepto.objects.update_or_create(
            codigo=codigo,
            defaults={
                "nombre": nombre,
                "descripcion": nombre,
                "tipo": tipo,
                "clase": "empleado",
                "salarial": salarial,
                "afecta_ibc": salarial,
                "tipo_valor": "manual",
                "es_sistema": True,
                "activo": True,
            },
        )


class Migration(migrations.Migration):

    dependencies = [
        ("nomina", "0028_nomina_electronica"),
    ]

    operations = [
        migrations.RunPython(_conceptos_nel_faclatam, migrations.RunPython.noop),
    ]
