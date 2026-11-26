"""Constraints de unicidad y permiso generate_cierrecontable."""

from django.db import migrations, models
from django.db.models import Q


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0019_cierre_contable_generacion"),
    ]

    operations = [
        migrations.AlterModelOptions(
            name="cierrecontable",
            options={
                "ordering": ["descripcion"],
                "permissions": [
                    ("generate_cierrecontable", "Generar cierre contable"),
                ],
                "verbose_name": "cierre contable",
                "verbose_name_plural": "cierres contables",
            },
        ),
        migrations.AddConstraint(
            model_name="cierrecontablecuentacerrar",
            constraint=models.UniqueConstraint(
                fields=("cierre_contable", "cuenta_contable_cerrar"),
                name="uq_ctp_cierre_contable_cuenta_cerrar",
            ),
        ),
        migrations.AddConstraint(
            model_name="cierrecontablegeneracion",
            constraint=models.UniqueConstraint(
                condition=Q(("estado", "COMPLETADO")),
                fields=("cierre_contable", "anio"),
                name="uq_ctp_cierre_gen_completado_cierre_anio",
            ),
        ),
        migrations.AddConstraint(
            model_name="cierrecontablegeneracion",
            constraint=models.UniqueConstraint(
                condition=Q(
                    ("estado__in", ["PENDIENTE", "EN_EJECUCION"]),
                ),
                fields=("cierre_contable", "anio"),
                name="uq_ctp_cierre_gen_activo_cierre_anio",
            ),
        ),
    ]
