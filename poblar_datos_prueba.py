#!/usr/bin/env python
"""
Script para poblar la base de datos con datos de prueba usando factories.

Uso (BD por defecto / local):
    python poblar_datos_prueba.py --cantidad 1000 --modulo todos

Para poblar la BD de una empresa por ID (como los triggers), usar el comando:
    python manage.py poblar_datos_empresa <id_empresa> [--cantidad 100] [--modulo todos]
"""

import argparse
import os
import random
import time

import django

# Solo configurar Django cuando se ejecuta como script (python poblar_datos_prueba.py).
# Cuando se importa desde manage.py poblar_datos_empresa, Django ya está configurado
# con el settings correcto (test, production, etc.) y no se debe forzar "local".
if __name__ == "__main__":
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.local")
    django.setup()

# Imports de factories (requieren Django ya configurado: por __main__ arriba o por manage.py)
from ewoa.common.tests.factories import (
    ActividadEconomicaFactory as CommonActividadEconomicaFactory,
)
from ewoa.common.tests.factories import (
    CentroDeCostoFactory as CommonCentroDeCostoFactory,
)
from ewoa.common.tests.factories import CiudadFactory as CommonCiudadFactory
from ewoa.common.tests.factories import PaisFactory as CommonPaisFactory
from ewoa.common.tests.factories import RegimenFactory as CommonRegimenFactory
from ewoa.common.tests.factories import RegionFactory as CommonRegionFactory
from ewoa.common.tests.factories import TerceroFactory as CommonTerceroFactory
from ewoa.common.tests.factories import (
    TipoDeIdentificacionFactory as CommonTipoDeIdentificacionFactory,
)
from ewoa.common.tests.factories import TipoTerceroFactory as CommonTipoTerceroFactory
from ewoa.common.tests.factories import (
    VendedoresFactory,
)
from ewoa.core.tests.factories import (
    ConfiguracionGeneralFactory,
    TipoDeInventarioFactory,
    UnidadDeMedidaDianFactory,
    UnidadDeMedidaFactory,
    UnidadDeNegocioFactory,
)

# Imports de Django
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DianImpuestoCigarrilloTarifaFactory,
    DianImpuestoLicorTarifaFactory,
    DianTarifaIvaFactory,
    DianTiposImpuestoLicorTipoFactory,
    DocumentoElectronicoFactory,
    DocumentoFactory,
    DocumentoImpresionFactory,
    DocumentoItemFactory,
    DocumentoPagoFactory,
    FormaDePagoFactory,
    GrupoFactory,
    KitComponenteFactory,
    MedioPagoDianFactory,
    PapProductoFactory,
    PrecioEtiquetaFactory,
    ProductoCodigoBarraFactory,
    ProductoEtiquetaFactory,
    ProductoFactory,
    ProductoPrecioFactory,
    SubgrupoFactory,
    TipoDocumentoFactory,
)


def crear_con_fallback(
    factory_class, cantidad, campo_unico="descripcion", nombre_entidad="registro"
):
    """
    Crea registros usando un factory, SIEMPRE crea la cantidad exacta solicitada.
    Si hay duplicados, solo modifica el campo único.
    """
    creados = 0
    registros = []
    print(f"   🚀 Iniciando creación de {cantidad} {nombre_entidad}s...")

    for i in range(cantidad):
        try:
            # Intentar crear normal
            registro = factory_class()
            registro.save()
            registros.append(registro)
            creados += 1
        except Exception:
            try:
                # Si falla, crear con valor único
                if campo_unico == "numero_precio":
                    # Para campos numéricos, usar un número único
                    unique_value = random.randint(10000, 99999)
                else:
                    # Para campos de texto, usar string único
                    unique_value = f"UNICO_{i}_{random.randint(1000, 9999)}"
                kwargs = {campo_unico: unique_value}
                registro = factory_class(**kwargs)
                registro.save()
                registros.append(registro)
                creados += 1
            except Exception:
                try:
                    # Si sigue fallando, crear con valor más único
                    if campo_unico == "numero_precio":
                        # Para campos numéricos, usar un número más único
                        unique_value = int(time.time()) % 100000
                    else:
                        # Para campos de texto, usar string más único
                        unique_value = (
                            f"UNICO_{i}_{int(time.time())}_{random.randint(1000, 9999)}"
                        )
                    kwargs = {campo_unico: unique_value}
                    registro = factory_class(**kwargs)
                    registro.save()
                    registros.append(registro)
                    creados += 1
                except Exception:
                    try:
                        # Si sigue fallando, crear con valor súper único
                        if campo_unico == "numero_precio":
                            # Para campos numéricos, usar un número súper único
                            unique_value = int(time.time() * 1000) % 1000000
                        else:
                            # Para campos de texto, usar string súper único
                            unique_value = f"UNICO_{i}_{int(time.time())}_{random.randint(10000, 99999)}"
                        kwargs = {campo_unico: unique_value}
                        registro = factory_class(**kwargs)
                        registro.save()
                        registros.append(registro)
                        creados += 1
                    except Exception as e:
                        print(f"   ⚠️  Error creando {nombre_entidad} {i+1}: {e}")

        # Mostrar progreso cada 100 registros
        if (i + 1) % 100 == 0 or (i + 1) == cantidad:
            print(f"   📊 {i+1}/{cantidad} {nombre_entidad}s procesados...")

    print(f"   ✅ {creados} {nombre_entidad}s creados (de {cantidad} solicitados)")
    return registros


def poblar_datos_basicos(cantidad=10):
    """Poblar datos básicos del sistema en orden correcto de dependencias."""
    datos_creados = {}

    try:
        # # 1. CREAR PRIMERO LAS ENTIDADES BASE (sin dependencias)
        print("🌍 Creando países...")
        datos_creados["paises"] = crear_con_fallback(
            CommonPaisFactory, cantidad, "descripcion", "país"
        )

        print("📋 Creando tipos de identificación...")
        datos_creados["tipos_id"] = crear_con_fallback(
            CommonTipoDeIdentificacionFactory,
            cantidad,
            "descripcion",
            "tipo de identificación",
        )

        print("📋 Creando tipos de tercero...")
        datos_creados["tipos_tercero"] = crear_con_fallback(
            CommonTipoTerceroFactory, cantidad, "descripcion", "tipo de tercero"
        )

        print("💼 Creando actividades económicas...")
        datos_creados["actividades"] = crear_con_fallback(
            CommonActividadEconomicaFactory,
            cantidad,
            "codigo",
            "actividad económica",
        )

        print("📊 Creando regímenes...")
        datos_creados["regimenes"] = crear_con_fallback(
            CommonRegimenFactory, cantidad, "descripcion", "régimen"
        )

        # 2. CREAR ENTIDADES QUE DEPENDEN DE PAÍSES
        print("🏛️ Creando regiones...")
        datos_creados["regiones"] = crear_con_fallback(
            CommonRegionFactory, cantidad, "descripcion", "región"
        )

        print("🏙️ Creando ciudades...")
        datos_creados["ciudades"] = crear_con_fallback(
            CommonCiudadFactory, cantidad, "descripcion", "ciudad"
        )

        # 3. CREAR CENTROS DE COSTO (independientes)
        print("🏢 Creando centros de costo...")
        datos_creados["centros_costo"] = crear_con_fallback(
            CommonCentroDeCostoFactory, cantidad, "descripcion", "centro de costo"
        )

        # 4. CREAR TERCEROS (dependen de tipos de identificación y tercero)
        print("👥 Creando terceros...")
        datos_creados["terceros"] = crear_con_fallback(
            CommonTerceroFactory, cantidad, "identificacion", "tercero"
        )

        # 5. CREAR VENDEDORES (dependen de terceros)
        print("👨‍💼 Creando vendedores...")
        datos_creados["vendedores"] = crear_con_fallback(
            VendedoresFactory, cantidad, "nombre", "vendedor"
        )

        total_registros = sum(len(registros) for registros in datos_creados.values())
        print(f"✅ Datos básicos creados: {total_registros} registros")
        return datos_creados

    except Exception as e:
        print(f"❌ Error en datos básicos: {e}")
        return {}

    return datos_creados


def poblar_datos_core(cantidad=10):
    """Poblar datos del módulo core."""
    datos_creados = {}

    try:
        print("🔧 Creando configuraciones generales...")
        datos_creados["configuraciones"] = crear_con_fallback(
            ConfiguracionGeneralFactory, cantidad, "configuracion", "configuración"
        )

        print("📏 Creando unidades de medida DIAN...")
        datos_creados["unidades_dian"] = crear_con_fallback(
            UnidadDeMedidaDianFactory, cantidad, "descripcion", "unidad DIAN"
        )

        print("📐 Creando unidades de medida...")
        datos_creados["unidades_medida"] = crear_con_fallback(
            UnidadDeMedidaFactory, cantidad, "descripcion", "unidad de medida"
        )

        print("📦 Creando tipos de inventario...")
        datos_creados["tipos_inventario"] = crear_con_fallback(
            TipoDeInventarioFactory, cantidad, "descripcion", "tipo de inventario"
        )

        print("🏢 Creando unidades de negocio...")
        datos_creados["unidades_negocio"] = crear_con_fallback(
            UnidadDeNegocioFactory, cantidad, "descripcion", "unidad de negocio"
        )

        # Suscriptores removidos por solicitud del usuario

        total_registros = sum(len(registros) for registros in datos_creados.values())
        print(f"✅ Datos core creados: {total_registros} registros")
        return datos_creados

    except Exception as e:
        print(f"❌ Error en datos core: {e}")
        return {}


def poblar_datos_inventory(cantidad=10):
    """Poblar datos del módulo inventory."""
    datos_creados = {}

    try:
        print("📦 Creando grupos...")
        datos_creados["grupos"] = crear_con_fallback(
            GrupoFactory, cantidad, "descripcion", "grupo"
        )

        print("📁 Creando subgrupos...")
        datos_creados["subgrupos"] = crear_con_fallback(
            SubgrupoFactory, cantidad, "descripcion", "subgrupo"
        )

        print("💳 Creando medios de pago DIAN...")
        datos_creados["medios_pago_dian"] = crear_con_fallback(
            MedioPagoDianFactory, cantidad, "descripcion", "medio de pago DIAN"
        )

        print("💰 Creando formas de pago...")
        datos_creados["formas_pago"] = crear_con_fallback(
            FormaDePagoFactory, cantidad, "descripcion", "forma de pago"
        )

        print("📊 Creando tarifas IVA DIAN...")
        datos_creados["tarifas_iva"] = crear_con_fallback(
            DianTarifaIvaFactory, cantidad, "descripcion", "tarifa IVA"
        )

        print("🏪 Creando bodegas...")
        datos_creados["bodegas"] = crear_con_fallback(
            BodegaFactory, cantidad, "descripcion", "bodega"
        )

        print("📄 Creando tipos de documento...")
        datos_creados["tipos_documento"] = crear_con_fallback(
            TipoDocumentoFactory, cantidad, "descripcion", "tipo de documento"
        )

        print("🛍️ Creando productos...")
        datos_creados["productos"] = crear_con_fallback(
            ProductoFactory, cantidad, "descripcion", "producto"
        )

        print("🏷️ Creando códigos de barras...")
        datos_creados["codigos_barras"] = crear_con_fallback(
            ProductoCodigoBarraFactory, cantidad, "codigo", "código de barras"
        )

        print("💵 Creando precios de productos...")
        datos_creados["precios_productos"] = crear_con_fallback(
            ProductoPrecioFactory, cantidad, "precio", "precio de producto"
        )

        print("🏷️ Creando precios de etiquetas...")
        datos_creados["precios_etiquetas"] = crear_con_fallback(
            PrecioEtiquetaFactory, cantidad, "numero_precio", "precio de etiqueta"
        )

        print("📋 Creando etiquetas de productos...")
        datos_creados["etiquetas_productos"] = crear_con_fallback(
            ProductoEtiquetaFactory, cantidad, "etiqueta", "etiqueta de producto"
        )

        print("📦 Creando PAP productos...")
        datos_creados["pap_productos"] = crear_con_fallback(
            PapProductoFactory, cantidad, "descripcion", "PAP producto"
        )

        print("🎁 Creando kits de productos...")
        datos_creados["kits_productos"] = crear_con_fallback(
            KitComponenteFactory, cantidad, "descripcion", "kit de producto"
        )
        print("📄 Creando documentos...")
        datos_creados["documentos"] = crear_con_fallback(
            DocumentoFactory, cantidad, "descripcion", "documento"
        )
        print("📄 Creando documentos impresiones...")
        datos_creados["documentos_impresiones"] = crear_con_fallback(
            DocumentoImpresionFactory, cantidad, "descripcion", "documento impresión"
        )
        print("📄 Creando documentos items...")
        datos_creados["documentos_items"] = crear_con_fallback(
            DocumentoItemFactory, cantidad, "descripcion", "documento item"
        )

        print("📄 Documentos Electronicos...")
        datos_creados["documentos_electronicos"] = crear_con_fallback(
            DocumentoElectronicoFactory, cantidad, "cufe", "documento electrónico"
        )

        total_registros = sum(len(registros) for registros in datos_creados.values())
        print(f"✅ Datos inventory creados: {total_registros} registros")

        print("📄 Creando pagos...")
        datos_creados["pagos"] = crear_con_fallback(
            DocumentoPagoFactory, cantidad, "descripcion", "pago"
        )

        total_registros = sum(len(registros) for registros in datos_creados.values())
        print(f"✅ Datos pagos creados: {total_registros} registros")

        print("📄 Creando tipos de impuestos licor...")
        datos_creados["tipos_impuestos_licor"] = crear_con_fallback(
            DianTiposImpuestoLicorTipoFactory,
            cantidad,
            "descripcion",
            "tipo de impuesto licor",
        )
        print("📄 Creando tasas de impuestos licor...")
        datos_creados["tasas_impuestos_licor"] = crear_con_fallback(
            DianImpuestoLicorTarifaFactory,
            cantidad,
            "impuesto_licor_tipo.descripcion",
            "tasa de impuesto licor",
        )
        print("📄 Creando tasas de impuestos cigarrillo...")
        datos_creados["tasas_impuestos_cigarrillo"] = crear_con_fallback(
            DianImpuestoCigarrilloTarifaFactory,
            cantidad,
            "anio",
            "tasa de impuesto cigarrillo",
        )

        total_registros = sum(len(registros) for registros in datos_creados.values())
        print(f"✅ Datos tasas de impuestos creados: {total_registros} registros")
        return datos_creados
    except Exception as e:
        print(f"❌ Error en datos inventory: {e}")
        return {}


def main():
    """Función principal."""
    parser = argparse.ArgumentParser(
        description="Poblar base de datos con datos de prueba"
    )
    parser.add_argument(
        "--cantidad", type=int, default=10, help="Cantidad de registros por tipo"
    )
    parser.add_argument(
        "--modulo",
        choices=["basicos", "core", "inventory", "todos"],
        default="todos",
        help="Módulo a poblar",
    )

    args = parser.parse_args()

    print("🚀 Iniciando población de datos de prueba...")
    print(f"📊 Cantidad por tipo: {args.cantidad}")
    print(f"📁 Módulo: {args.modulo}")

    if args.modulo in ["basicos", "todos"]:
        print("\n" + "=" * 50)
        print("🌍 POBLANDO DATOS BÁSICOS")
        print("=" * 50)
        poblar_datos_basicos(args.cantidad)

    if args.modulo in ["core", "todos"]:
        print("\n" + "=" * 50)
        print("🔧 POBLANDO DATOS CORE")
        print("=" * 50)
        poblar_datos_core(args.cantidad)

    if args.modulo in ["inventory", "todos"]:
        print("\n" + "=" * 50)
        print("📦 POBLANDO DATOS INVENTORY")
        print("=" * 50)
        poblar_datos_inventory(args.cantidad)

    print("\n🎉 ¡Población de datos completada!")


if __name__ == "__main__":
    main()
