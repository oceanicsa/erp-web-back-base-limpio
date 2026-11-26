from django.db import migrations, models

import ewoa.users.fields


class Migration(migrations.Migration):
    dependencies = [
        ("nomina", "0005_encabezado_nombre_detalle_error"),
    ]

    operations = [
        migrations.AddField(
            model_name="empleado",
            name="foto",
            field=ewoa.users.fields.Base64Field(
                blank=True, default=None, null=True, verbose_name="foto"
            ),
        ),
        migrations.AddField(
            model_name="empleado",
            name="activo",
            field=models.BooleanField(default=True, verbose_name="activo"),
        ),
        migrations.AddField(
            model_name="empleado",
            name="tipo_revision_salarial",
            field=models.CharField(
                blank=True,
                choices=[
                    ("Anual", "Anual"),
                    ("Semestral", "Semestral"),
                    ("No aplica", "No aplica"),
                ],
                default="",
                max_length=20,
                verbose_name="tipo de revisión salarial",
            ),
        ),
        migrations.AddField(
            model_name="empleado",
            name="fecha_revision_cesantias",
            field=models.DateField(
                blank=True, null=True, verbose_name="fecha de revisión de cesantías"
            ),
        ),
        migrations.AddField(
            model_name="contratoempleado",
            name="contrato_pdf",
            field=models.TextField(
                blank=True, default=None, null=True, verbose_name="contrato PDF"
            ),
        ),
    ]
