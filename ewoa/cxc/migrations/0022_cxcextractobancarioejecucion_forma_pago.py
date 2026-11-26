"""Forma de pago en extracto bancario; cuenta bancaria opcional."""

from django.db import migrations, models
import django.db.models.deletion


def _resolver_forma_pago_default(apps, schema_editor):
    FormaDePago = apps.get_model("inventory", "FormaDePago")
    Ejecucion = apps.get_model("cxc", "CxcExtractoBancarioEjecucion")
    db_alias = schema_editor.connection.alias
    qs = FormaDePago.objects.using(db_alias).filter(activo=True, para_ventas=True)
    forma = qs.filter(descripcion__iexact="Transferencia").first()
    if not forma:
        forma = qs.filter(descripcion__icontains="transfer").first()
    if not forma:
        forma = qs.order_by("id").first()
    if not forma:
        forma = (
            FormaDePago.objects.using(db_alias).filter(activo=True).order_by("id").first()
        )
    if not forma:
        return
    Ejecucion.objects.using(db_alias).filter(forma_pago__isnull=True).update(
        forma_pago_id=forma.id
    )


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0001_initial"),
        ("cxc", "0021_merge_20260910_0823"),
    ]

    operations = [
        migrations.AddField(
            model_name="cxcextractobancarioejecucion",
            name="forma_pago",
            field=models.ForeignKey(
                null=True,
                on_delete=django.db.models.deletion.RESTRICT,
                related_name="cxc_extractos_bancarios",
                to="inventory.formadepago",
                verbose_name="forma de pago",
            ),
        ),
        migrations.RunPython(
            _resolver_forma_pago_default,
            migrations.RunPython.noop,
        ),
        migrations.AlterField(
            model_name="cxcextractobancarioejecucion",
            name="forma_pago",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.RESTRICT,
                related_name="cxc_extractos_bancarios",
                to="inventory.formadepago",
                verbose_name="forma de pago",
            ),
        ),
        migrations.AlterField(
            model_name="cxcextractobancarioejecucion",
            name="cuenta_bancaria_caja",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.RESTRICT,
                related_name="extractos_bancarios",
                to="cxc.cuentabancariacaja",
                verbose_name="cuenta bancaria",
            ),
        ),
    ]