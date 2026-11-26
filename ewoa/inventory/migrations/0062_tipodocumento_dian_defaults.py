# Generated manually

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0061_merge_20260529_0937"),
    ]

    operations = [
        migrations.AddField(
            model_name="tipodocumento",
            name="motivo_nota_dian",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="tipos_documento_motivo_nota_dian",
                to="inventory.dianmotivosnotasdc",
                verbose_name="Motivo nota Dian predeterminado",
            ),
        ),
        migrations.AddField(
            model_name="tipodocumento",
            name="tipo_operacion_dian",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="tipos_documento_tipo_operacion_dian",
                to="inventory.diantiposoperaciones",
                verbose_name="Tipo de operación Dian predeterminado",
            ),
        ),
    ]
