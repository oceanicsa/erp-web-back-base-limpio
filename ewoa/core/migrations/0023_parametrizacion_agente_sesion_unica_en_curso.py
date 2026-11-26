from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0022_parametrizacion_agente_sesion"),
    ]

    operations = [
        migrations.AddConstraint(
            model_name="parametrizacionagentesesion",
            constraint=models.UniqueConstraint(
                condition=models.Q(("estado", "en_curso")),
                fields=("usuario",),
                name="uniq_par_ag_sesion_en_curso_por_usuario",
            ),
        ),
    ]
