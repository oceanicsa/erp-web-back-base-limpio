from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0034_erp_plataforma_acceso_control"),
    ]

    operations = [
        migrations.AddField(
            model_name="erpplataformaaccesocontrol",
            name="mensaje_ingreso_en",
            field=models.TextField(blank=True, default=""),
        ),
    ]
