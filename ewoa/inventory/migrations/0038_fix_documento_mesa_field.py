from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0037_merge_20260325_0925"),
    ]

    operations = [
        migrations.RemoveField(
            model_name="documento",
            name="mesa_id",
        ),
        migrations.AlterField(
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
