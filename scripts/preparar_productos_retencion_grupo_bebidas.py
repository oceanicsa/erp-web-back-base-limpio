"""Crea 2 productos en grupo Bebidas (≠ Comida) + asegura config ReteICA empresa."""
from __future__ import annotations

import os
import sys
from decimal import Decimal
from pathlib import Path

import django

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.test")
django.setup()

from django.utils import timezone

from ewoa.core.middleware import clear_current_db_name, set_current_db_name
from ewoa.core.services.company_db_resolver import get_company_db_name
from ewoa.inventory.models.grupo import Grupo
from ewoa.inventory.models.productos import Producto, ProductoPrecio
from ewoa.inventory.models.tipo_inventario import TipoDeInventario
from ewoa.contabilidad.models.config_rete_ica import (
    ConfigReteIcaEmpresa,
    PCT_ICA_PORCENTAJE_DEFAULT,
)
from ewoa.contabilidad.models.concepto_retencion import ConceptoRetencion
from ewoa.contabilidad.models.tipo_inventario_retencion_cuenta_contable import (
    TipoInventarioRetencionCuentaContable,
)
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas, TipoCuentaChoices
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants

EMPRESA_ID = int(os.environ.get("EMPRESA_ID", "13"))
GRUPO_DESC = os.environ.get("GRUPO_DESC", "Bebidas")


def main() -> None:
    db = get_company_db_name(EMPRESA_ID)
    if not db:
        raise SystemExit(f"Sin BD para empresa {EMPRESA_ID}")
    set_current_db_name(db)
    print(f"empresa={EMPRESA_ID} db={db}")

    grupo = Grupo.objects.filter(descripcion__iexact=GRUPO_DESC, activo=True).first()
    if grupo is None:
        grupo = Grupo.objects.create(descripcion=GRUPO_DESC, activo=True)
        print(f"Grupo creado id={grupo.id} {grupo.descripcion}")
    else:
        print(f"Grupo existente id={grupo.id} {grupo.descripcion}")

    plantilla = (
        Producto.objects.filter(activo=True, tarifa_iva_id__isnull=False, grupo_id__isnull=False)
        .order_by("id")
        .first()
    )
    if plantilla is None:
        plantilla = Producto.objects.filter(activo=True, tarifa_iva_id__isnull=False).first()
    if plantilla is None:
        raise SystemExit("No hay producto plantilla con tarifa IVA")

    tipo_inv = TipoDeInventario.objects.filter(descripcion__icontains="Mercanc").first()
    if tipo_inv is None:
        tipo_inv = plantilla.tipo_inventario
    print(f"Plantilla producto={plantilla.id} tipo_inv={tipo_inv.id if tipo_inv else None}")

    # Asegurar parametrización RF/RI del grupo para FV y FC
    concepto = ConceptoRetencion.objects.filter(anio=2026, pk=23).first()
    if concepto is None:
        concepto = (
            ConceptoRetencion.objects.filter(anio=2026)
            .exclude(valor_base_uvt__gt=50)
            .order_by("id")
            .first()
        )
    if concepto is None:
        raise SystemExit("Sin ConceptoRetencion 2026")

    cuenta = (
        PlanDeCuentas.objects.filter(
            activo=True,
            tipo_cuenta=TipoCuentaChoices.DETALLE,
            cuenta_contable__startswith="2365",
        )
        .order_by("cuenta_contable")
        .first()
    )
    if cuenta is None:
        raise SystemExit("Sin cuenta 2365 detalle")

    for clase in (
        TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
    ):
        obj, created = TipoInventarioRetencionCuentaContable.objects.update_or_create(
            grupo=grupo,
            clase_documento=clase,
            defaults={
                "concepto_retencion": concepto,
                "cuenta_retefuente_declarante": cuenta,
                "cuenta_retefuente_no_declarante": cuenta,
                "cuenta_reteica_declarante": cuenta,
                "cuenta_reteica_no_declarante": cuenta,
            },
        )
        print(
            f"TI_RET {'creado' if created else 'ok'} clase={clase} "
            f"grupo={grupo.id} concepto={concepto.id} cuenta={cuenta.cuenta_contable}"
        )

    # Config ReteICA empresa (automático FC/DS)
    ica, ica_created = ConfigReteIcaEmpresa.objects.get_or_create(
        registro_unico=True,
        defaults={
            "pct_ica": PCT_ICA_PORCENTAJE_DEFAULT,
            "valor_por_1000": Decimal("10.000000"),
            "monto_minimo": Decimal("0"),
            "activo": True,
            "modificado_por_usuario": True,
        },
    )
    if not ica.activo or Decimal(str(ica.valor_por_1000 or 0)) <= 0:
        ica.activo = True
        ica.valor_por_1000 = Decimal("10.000000")
        ica.pct_ica = PCT_ICA_PORCENTAJE_DEFAULT
        ica.monto_minimo = Decimal("0")
        ica.modificado_por_usuario = True
        ica.save()
    print(
        f"ConfigReteIcaEmpresa {'creado' if ica_created else 'ok'} "
        f"por_mil={ica.valor_por_1000} monto_min={ica.monto_minimo} activo={ica.activo}"
    )

    productos_def = [
        {
            "codigo": "prd-jugo-naranja-ret",
            "descripcion": "Jugo de Naranja Natural (prueba retención)",
            "precio": Decimal("15000.0000"),
        },
        {
            "codigo": "prd-gaseosa-cola-ret",
            "descripcion": "Gaseosa Cola 400ml (prueba retención)",
            "precio": Decimal("4500.0000"),
        },
    ]

    creados = []
    for pdata in productos_def:
        prod = Producto.objects.filter(codigo=pdata["codigo"]).first()
        if prod is None:
            prod = Producto(
                codigo=pdata["codigo"],
                descripcion=pdata["descripcion"],
                grupo=grupo,
                tipo_inventario=tipo_inv,
                unidad_medida=plantilla.unidad_medida,
                tarifa_iva=plantilla.tarifa_iva,
                tarifa_inc=plantilla.tarifa_inc,
                maneja_existencias=False,
                usar_en_facturacion=True,
                activo=True,
                fecha_creacion=timezone.localdate(),
                costo_ultimo=(pdata["precio"] * Decimal("0.6")).quantize(Decimal("0.0001")),
            )
            # Copiar campos opcionales seguros
            for attr in ("subgrupo", "tarifa_ibua", "icui_aplica"):
                if hasattr(prod, attr) and hasattr(plantilla, attr):
                    setattr(prod, attr, getattr(plantilla, attr))
            prod.save()
            print(f"Producto CREADO id={prod.id} {prod.codigo} {prod.descripcion}")
        else:
            prod.grupo = grupo
            prod.tipo_inventario = tipo_inv
            prod.activo = True
            prod.usar_en_facturacion = True
            prod.descripcion = pdata["descripcion"]
            prod.save(
                update_fields=[
                    "grupo",
                    "tipo_inventario",
                    "activo",
                    "usar_en_facturacion",
                    "descripcion",
                    "updated_at",
                ]
            )
            print(f"Producto ACTUALIZADO id={prod.id} {prod.codigo}")

        numero_precio = 1
        precio_plantilla = ProductoPrecio.objects.filter(producto=plantilla).order_by(
            "numero_precio"
        ).first()
        if precio_plantilla is not None:
            numero_precio = precio_plantilla.numero_precio
        pp, pp_created = ProductoPrecio.objects.update_or_create(
            producto=prod,
            numero_precio=numero_precio,
            defaults={
                "precio": pdata["precio"].quantize(Decimal("0.0001")),
                "activo": True,
            },
        )
        print(
            f"  Precio {'creado' if pp_created else 'ok'} "
            f"n={numero_precio} = {pdata['precio']}"
        )

        creados.append(prod)

    print("\n=== LISTO PARA PROBAR ===")
    print(f"Grupo: {grupo.id} — {grupo.descripcion} (NO es Comida)")
    print(f"Concepto RF: {concepto.id} — {concepto.concepto}")
    print(
        f"  % declarante={concepto.pct_declarante} "
        f"% no_declarante={concepto.pct_no_declarante} "
        f"base_uvt={concepto.valor_base_uvt}"
    )
    print(f"ReteICA empresa: {ica.valor_por_1000} por mil (≈ {ica.pct_ica}%)")
    print("Productos:")
    for p in creados:
        print(f"  id={p.id} codigo={p.codigo} — {p.descripcion}")
    print(
        "\nNota: ReteICA AUTOMÁTICO (regla ri.municipal) solo aplica en "
        "Factura Compra / Documento Soporte (natural no declarante, misma ciudad, "
        "y solo si hubo ReteFuente). En Factura Venta el ICA automático no corre; "
        "allí RF sí puede calcularse si el tercero es agente retenedor."
    )
    clear_current_db_name()


if __name__ == "__main__":
    main()
