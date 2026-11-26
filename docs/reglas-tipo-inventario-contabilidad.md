# Reglas de tipo de inventario (motor contabilidad v1)

Tercer extractor del motor de inventario, después de **forma de pago** y **terceros/retenciones**.

## Arquitectura en dos fases

El motor no persiste líneas hasta validar todo el contexto:

1. **`preparar_contexto`** — carga ítems y resuelve parametrización (solo lectura).
2. **`validar_motor_inventario`** — forma de pago → retenciones → tipo inventario (sin líneas).
3. **`generar_lineas_desde_contexto`** — construye el asiento propuesto.
4. El consumidor persiste en una única transacción.

Orquestador: `contexto_motor_inventario.py`. Capas TI: `tipo_inventario_reglas_v1.py`.

## Fuente de datos

| Campo | Origen | Obligatorio |
|-------|--------|-------------|
| Tipo inventario | `producto.tipo_inventario` por ítem | Sí |
| Tarifa IVA | `documento_item.impuesto_iva` | Sí |
| Base | `tot_base` o `tot_gran_total − tot_valor_iva` | Sí |
| IVA | `tot_valor_iva` | No (0 si exento/excluido) |
| Impuestos especiales | `ibua_valor`, `icui_valor`, `licor_valor`, `cigarrillo_valor`, `tot_valor_inc` | Solo mercancía |
| Costo movimiento | `costo_unitario × cantidad` (si ítem = 0, cascada saldos/`costo_ultimo`) | Si aplica inventario/costo |
| Parametrización cabecera | `inp_tipo_inventario_cuenta_contable` | Sí |
| Parametrización por tarifa | `inp_tipo_inventario_tarifa_iva_cuenta_contable` | Sí |

## Capas por ítem

| Capa | Condición | Cuenta PUC |
|------|-----------|------------|
| **Base** | Siempre | `cuenta_contable_proceso` (tarifa IVA) |
| **IVA** | Tarifa no exenta/excluida y `tot_valor_iva > 0` | `cuenta_contable_iva` |
| **IBUA / ICUI / licor / cigarrillo** | Tipo = mercancía y valor > 0 | Cuentas en cabecera TI |
| **INC** | Mercancía, `tot_valor_inc > 0` | `inp_tipo_inventario_tarifa_inc_cuenta_contable` |
| **Inventario** | `controla_inventario`, costo > 0, **no familia compra** (FC/DS/NC/ND compra: el costo va en proceso) | `cuenta_contable_inventario` |
| **Costo ventas** | FV (+ notas FV), no servicio/activo fijo, `controla_inventario`, costo > 0 | `cuenta_contable_costo` |

## Naturaleza contable

| Capa | FV | FC |
|------|----|----|
| Base, IVA, impuestos | Opuesta a forma de pago (DB si FP es CR) | Opuesta a forma de pago |
| Inventario (salida/entrada) | CR (salida) | DB (entrada) |
| Costo de ventas (FV) | DB | — |

La base e impuestos van al **lado opuesto de forma de pago** para cuadrar con cartera/CxP. Inventario y costo siguen la lógica de movimiento de existencias.

## Retenciones y base

Si hay retenciones, las líneas de **capa base** se reducen en el total retenido (`reducir_lineas_por_monto`). Forma de pago permanece al bruto.

## Códigos de error

| Código | Situación |
|--------|-----------|
| `CTBEVT_008` | Ítem sin tipo de inventario |
| `CTBEVT_030` | Sin parametrización TI o cuenta requerida (`TINVPUC_003`) |
| `CTBEVT_031` | Ítem sin tarifa IVA |
| `CTBEVT_032` | Impuesto con valor pero sin cuenta parametrizada |
| `CTBEVT_033` | FV/notas con inventario: sin costo unitario (ítem ni producto) |
| `CTBEVT_018` | Base insuficiente para cubrir retenciones |

## Trazabilidad

Cada línea incluye en `observaciones`: capa (`base`, `iva`, `inventario`, …), `item`, tipo inventario y `documento_item_id`.

## Implementación

- Módulo: `ewoa/contabilidad/services/motor_reglas_contables/tipo_inventario_reglas_v1.py`
- Integración: `contexto_motor_inventario.py` → `inventario_v1.py`
