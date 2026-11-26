# Migración para crear la extensión unaccent en la BD (requerida por búsquedas __unaccent)
# Se ejecuta al hacer migrate en cada BD (default y BDs de empresa).

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("common", "0002_initial"),
    ]

    operations = [
        migrations.RunSQL(
            sql="CREATE EXTENSION IF NOT EXISTS unaccent;",
            reverse_sql=migrations.RunSQL.noop,
        ),
    ]
