from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0013_denominacionesefectivo"),
    ]

    operations = [
        migrations.AddField(
            model_name="suscriptorempresa",
            name="ia_consultas_activo",
            field=models.BooleanField(
                default=False,
                help_text="Habilita OceanicIA para la empresa.",
                verbose_name="consultas IA activas",
            ),
        ),
        migrations.AddField(
            model_name="suscriptorempresa",
            name="ia_limite_consultas_mensual",
            field=models.PositiveIntegerField(
                blank=True,
                help_text="Máximo de consultas IA ejecutables en el periodo de vigencia.",
                null=True,
                verbose_name="límite consultas IA por periodo",
            ),
        ),
        migrations.AddField(
            model_name="suscriptorempresa",
            name="ia_consultas_vigencia_hasta",
            field=models.DateField(
                blank=True,
                help_text="Fecha fin del periodo de cupo de consultas IA.",
                null=True,
                verbose_name="vigencia consultas IA hasta",
            ),
        ),
    ]
