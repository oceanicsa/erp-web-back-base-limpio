from django.db import migrations, models
import django.core.validators


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0066_producto_tarifa_iva_required"),
    ]

    operations = [
        migrations.AlterField(
            model_name="dianimpuestocigarrillotarifa",
            name="tarifa",
            field=models.DecimalField(
                decimal_places=2,
                max_digits=7,
                validators=[django.core.validators.MinValueValidator(0)],
                verbose_name="tarifa",
            ),
        ),
    ]
