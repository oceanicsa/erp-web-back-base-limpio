# Reglas de retenciones por tercero (motor contabilidad v1)

Segundo extractor del motor de inventario, después del bloque **forma de pago**.

## Fuente de datos

| Campo | Origen | Obligatorio |
|-------|--------|-------------|
| `es_declarante` | `ttp_tercero.es_declarante` | Sí (boolean; default `false`) |
| `tipo_operacion` | `inm_documento.tipo_operacion` o `concepto_compra` del tipo de inventario en ítems | Sí si hay retenciones |
| `tot_valor_retefuente` | Cabecera documento | No (default 0) |
| `tot_valor_reteica` | Cabecera documento | No (default 0) |
| Cuentas PUC | `inp_tipo_inventario_retencion_cuenta_contable` | Sí si hay retenciones |

Los **montos** los calcula el módulo de inventario al grabar el documento; este motor solo contabiliza los totales recibidos.

### Tipo de operación (CA-02)

Valores: `compras` (1), `servicios` (2), `honorarios` (3), `arrendamiento` (4).

1. Si `inm_documento.tipo_operacion` está informado → se usa ese valor.
2. Si es `null` → se infiere del `concepto_compra` de los tipos de inventario de los ítems.
3. Si ningún ítem tiene concepto distinto de *Ninguno* → `CTBEVT_014`.
4. Si los ítems mezclan conceptos distintos → `CTBEVT_015`.

## Tabla de reglas (naturaleza y aplicación)

| Doc | Tipo operación | Declarante | Retefuente | Rete ICA |
|-----|----------------|------------|------------|----------|
| FV | Todos | Sí | DB — cuenta activo | DB — cuenta activo |
| FV | Todos | No | DB — cuenta activo | No aplica |
| FC | Compras | Sí | CR — cuenta pasivo | No aplica |
| FC | Servicios / Honorarios / Arrendamiento | Sí | CR | CR |
| FC | Todos | No | CR | CR |

### Cuentas por defecto del sistema

| Clave | FV (activo DB) | FC (pasivo CR) |
|-------|----------------|----------------|
| Retefuente | `135515` | `236540` |
| Rete ICA | `135518` (PUC sembrado; HU cita `135548` parametrizable) | `236801` |

Cada empresa puede sobreescribirlas en `inp_tipo_inventario_retencion_cuenta_contable` (por tipo de inventario × clase documento).

## Cuadre del asiento

Con retenciones, el motor:

1. Mantiene **forma de pago** al total bruto (`tot_gran_total`).
2. Reduce las líneas de **proceso** (tipo inventario) en el total retenido.
3. Añade líneas de retención en la naturaleza correspondiente (DB FV / CR FC).

Así el asiento cuadra: forma de pago + retenciones = proceso.

## Códigos de error

| Código | Situación |
|--------|-----------|
| `CTBEVT_013` | Documento sin tercero |
| `CTBEVT_014` | Tipo de operación no definido |
| `CTBEVT_015` | Tipos de operación mixtos en ítems |
| `CTBEVT_016` | Sin parametrización o cuenta de retención |
| `CTBEVT_017` | Valor de retención presente pero regla no aplica |
| `CTBEVT_018` | Proceso no cubre el monto retenido |

## Trazabilidad (CA-09)

Cada línea de retención incluye en `observaciones`: clave (`retefuente` / `reteica`), tipo de operación, flag declarante y origen de cuenta (`empresa`).

## Implementación

- Módulo: `ewoa/contabilidad/services/motor_reglas_contables/terceros_reglas_v1.py`
- Integración: `inventario_v1.py` (después de forma de pago, antes de proceso)
- Migración campos documento: `inventory/0073_documento_retenciones_tipo_operacion.py`

## Pendiente

- ReteIVA y autoretenedores (fase 2).
