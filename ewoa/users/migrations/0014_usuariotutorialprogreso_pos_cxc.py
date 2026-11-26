from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0013_usuariotutorialprogreso"),
    ]

    operations = [
        migrations.AddField(
            model_name="usuariotutorialprogreso",
            name="pos_step_id",
            field=models.CharField(default="welcome", max_length=64),
        ),
        migrations.AddField(
            model_name="usuariotutorialprogreso",
            name="pos_completed",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="usuariotutorialprogreso",
            name="cxc_step_id",
            field=models.CharField(default="welcome", max_length=64),
        ),
        migrations.AddField(
            model_name="usuariotutorialprogreso",
            name="cxc_completed",
            field=models.BooleanField(default=False),
        ),
    ]
