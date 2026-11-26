# Generated manually - añade columnas vendedor a users_user (BDs empresa)

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0002_remove_usuarioimprimirmarcado_imprimir_marcado_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="user",
            name="es_vendedor",
            field=models.BooleanField(default=False, verbose_name="es vendedor"),
        ),
        migrations.AddField(
            model_name="user",
            name="codigo_vendedor",
            field=models.CharField(
                blank=True, max_length=20, verbose_name="código vendedor"
            ),
        ),
        migrations.AddField(
            model_name="user",
            name="mostrar_lista_descuentos",
            field=models.BooleanField(
                default=False, verbose_name="mostrar lista de descuentos"
            ),
        ),
    ]
