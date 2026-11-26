# Merge de 0004 y 0006 para unir las dos ramas (0002->0003->0004 y 0002->0005->0006).

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("common", "0004_alter_tercerocontrato_table"),
        ("common", "0006_merge_20260207_0853"),
    ]

    operations = [
    ]
