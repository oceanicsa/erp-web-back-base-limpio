from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("marketing", "0007_servicio_cliente_refactor"),
    ]

    operations = [
        migrations.RemoveField(
            model_name="configuracionmarketing",
            name="fecha_especial_activo",
        ),
        migrations.RemoveField(
            model_name="configuracionmarketing",
            name="te_extranamos_activo",
        ),
        migrations.RemoveField(
            model_name="configuracionmarketing",
            name="cupones_visitas_activo",
        ),
    ]
