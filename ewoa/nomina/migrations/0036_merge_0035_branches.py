# Merge migration — resuelve dos ramas 0035 en nomina (pytest local).

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        (
            "nomina",
            "0035_alter_nominaconceptocalculado_excluir_plano_banco_and_more",
        ),
        ("nomina", "0035_prestamo_inicio_abono_dotacion_valor"),
    ]

    operations = []
