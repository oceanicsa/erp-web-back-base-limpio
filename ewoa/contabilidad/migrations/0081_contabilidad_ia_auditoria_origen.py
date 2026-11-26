from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0080_config_conceptos_cxp_activo"),
    ]

    operations = [
        migrations.AddField(
            model_name="contabilidadiaauditoria",
            name="origen",
            field=models.CharField(
                db_index=True,
                default="inventario",
                max_length=16,
            ),
        ),
        migrations.AddIndex(
            model_name="contabilidadiaauditoria",
            index=models.Index(
                fields=["origen", "documento_inv_id", "-created_at"],
                name="idx_ctb_ia_aud_orig_doc",
            ),
        ),
    ]
