# Defaults en BD para domicilio (tenants con columna NOT NULL sin default manual)

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0096_documento_domicilio_campos"),
    ]

    operations = [
        migrations.RunSQL(
            sql="""
            ALTER TABLE inm_documento
                ALTER COLUMN domicilio_activo SET DEFAULT false;
            ALTER TABLE inm_documento
                ALTER COLUMN domicilio_monto SET DEFAULT 0;
            UPDATE inm_documento
                SET domicilio_activo = false
                WHERE domicilio_activo IS NULL;
            UPDATE inm_documento
                SET domicilio_monto = 0
                WHERE domicilio_monto IS NULL;
            """,
            reverse_sql=migrations.RunSQL.noop,
        ),
    ]
