from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("pos", "0003_rename_pos_kds_gru_seccion_9d4b2c_idx_pos_kds_gru_seccion_db9b3b_idx_and_more"),
        ("inventory", "0031_vista_resumen_folios_group_by_inc_folio"),
    ]

    operations = [
        migrations.AddField(
            model_name="documento",
            name="mesa",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="mesas_documentos",
                to="pos.posseccionmesa",
            ),
        ),
    ]
