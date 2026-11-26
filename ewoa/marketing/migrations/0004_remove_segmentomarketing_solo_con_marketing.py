from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("marketing", "0003_marketing_segmentos_eventos_tracking"),
    ]

    operations = [
        migrations.RemoveField(
            model_name="segmentomarketing",
            name="solo_con_marketing",
        ),
    ]
