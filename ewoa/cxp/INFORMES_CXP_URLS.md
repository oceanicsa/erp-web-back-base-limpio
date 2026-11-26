# Informes CxP - Rutas y ejemplos

Ruta base CxP:

`/api/cxp/`

---

## 1) Informe extracto cliente (JSON / PDF)

Ruta:

`/api/cxp/informe/extracto-cliente/`

Ejemplo JSON:

```text
https://TU_HOST/api/cxp/informe/extracto-cliente/?anio_inicial=2026&mes_inicial=1&anio_final=2026&mes_final=4&tercero=10
```

Ejemplo PDF:

```text
https://TU_HOST/api/cxp/informe/extracto-cliente/?anio_inicial=2026&mes_inicial=1&anio_final=2026&mes_final=4&tercero=10&imprimir=true
```

Parámetros frecuentes:

- Requeridos: `anio_inicial`, `mes_inicial`, `anio_final`, `mes_final`
- Opcionales: `tercero`, `bodega`, `tipo_tercero`, `imprimir`

---

## 2) Informe movimiento CxP (JSON / PDF)

Ruta:

`/api/cxp/informe/movimiento/`

Ejemplo JSON (histórico):

```text
https://TU_HOST/api/cxp/informe/movimiento/?fecha_inicial=2026-01-01&fecha_final=2026-04-30&mostrar_obligaciones=true&mostrar_notas_credito=true&modo=historico
```

Ejemplo PDF (saldos CxP):

```text
https://TU_HOST/api/cxp/informe/movimiento/?fecha_inicial=2026-01-01&fecha_final=2026-04-30&mostrar_obligaciones=true&mostrar_notas_credito=true&modo=saldos-cxp&imprimir=true
```

Parámetros:

- Requeridos: `fecha_inicial`, `fecha_final`
- Opcionales:
  - `fecha_inicial_vencimiento`, `fecha_final_vencimiento`
  - `prefijos` (ej: `prefijos=FC,NC` o repetido)
  - `numero`
  - `terceros` (ids)
  - `formas_pago` (ids)
  - `ciudades` (ids)
  - `descripcion`
  - `mostrar_obligaciones` (`true|false`)
  - `mostrar_notas_credito` (`true|false`)
  - `modo` (`historico` | `saldos-cxp`)
  - `imprimir` (`true` para PDF)

---

## 3) Informe cuentas por pagar por edades (PDF)

Ruta:

`/api/cxp/informe/cuentas-por-pagar-edades/`

Ejemplo básico:

```text
https://TU_HOST/api/cxp/informe/cuentas-por-pagar-edades/?fecha_corte=2026-04-30&presentacion=todo
```

Ejemplo con filtros:

```text
https://TU_HOST/api/cxp/informe/cuentas-por-pagar-edades/?fecha_corte=2026-04-30&presentacion=vencidos&tercero=10&bodega=2&tipo_tercero=1&plazos=30,60,90,120&dias_vencidos=30&saldo_mayor_a=100000
```

Parámetros:

- Requeridos: `fecha_corte`, `presentacion`
- Opcionales:
  - `tercero`
  - `bodega`
  - `tipo_tercero`
  - `plazos` (si no se envía: `30,60,90,120`)
  - `dias_vencidos`
  - `saldo_mayor_a`

Valores válidos de `presentacion`:

- `todo`
- `sin-vencer`
- `vencidos`

---

## 4) Informe listado de pagos / comprobantes (PDF)

Ruta:

`/api/cxp/comprobante-egreso/listado/`

Ejemplo (relación):

```text
https://TU_HOST/api/cxp/comprobante-egreso/listado/?tipo_documento=comprobante-egreso,nota_credito&fecha_inicial=2026-01-01&fecha_final=2026-04-30&presentacion=relacion&estado=todos
```

Ejemplo (pagos):

```text
https://TU_HOST/api/cxp/comprobante-egreso/listado/?tipo_documento=comprobante-egreso&fecha_inicial=2026-01-01&fecha_final=2026-04-30&presentacion=pagos&estado=activos&prefijo=PRU
```

Ejemplo (total por tercero):

```text
https://TU_HOST/api/cxp/comprobante-egreso/listado/?tipo_documento=nota_credito&fecha_inicial=2026-01-01&fecha_final=2026-04-30&presentacion=total-tercero&estado=todos&tercero=10
```

Parámetros:

- Requeridos:
  - `tipo_documento` (`comprobante-egreso` y/o `nota_credito`)
  - `fecha_inicial`
  - `fecha_final`
  - `presentacion` (`relacion` | `pagos` | `total-tercero`)
- Opcionales:
  - `prefijo`
  - `tercero`
  - `estado` (`todos` | `activos` | `anulados`)

