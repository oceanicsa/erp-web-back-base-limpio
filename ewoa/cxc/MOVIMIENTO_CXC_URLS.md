# Movimiento CxC - URLs de prueba

Ruta base de consulta:

`/api/cxc/informe/movimiento/`

Rutas de impresión:

- `/api/cxc/informe/movimiento-inf-total-cliente/`
- `/api/cxc/informe/movimiento-inf-cliente-factura/`
- `/api/cxc/informe/movimiento-inf-relacion-tipo/`

> Reemplaza `https://TU_HOST` por tu dominio o entorno local.

---

## 1) Consulta JSON de movimiento

```text
https://TU_HOST/api/cxc/informe/movimiento/?fecha_inicial=2026-01-01&fecha_final=2026-04-15&mostrar_facturas=true&mostrar_notas_credito=true&modo=historico
```

## 2) PDF informe total por cliente

```text
https://TU_HOST/api/cxc/informe/movimiento-inf-total-cliente/?fecha_inicial=2026-01-01&fecha_final=2026-04-15&mostrar_facturas=true&mostrar_notas_credito=true&modo=historico
```

## 3) PDF informe cliente - factura

```text
https://TU_HOST/api/cxc/informe/movimiento-inf-cliente-factura/?fecha_inicial=2026-01-01&fecha_final=2026-04-15&mostrar_facturas=true&mostrar_notas_credito=true&modo=historico
```

## 4) PDF informe relación por tipo

```text
https://TU_HOST/api/cxc/informe/movimiento-inf-relacion-tipo/?fecha_inicial=2026-01-01&fecha_final=2026-04-15&mostrar_facturas=true&mostrar_notas_credito=true&modo=historico
```

---

## Parámetros que reciben los endpoints

### Requeridos

- `fecha_inicial`: formato `YYYY-MM-DD`
- `fecha_final`: formato `YYYY-MM-DD`

### Opcionales

- `fecha_inicial_vencimiento`: formato `YYYY-MM-DD`
- `fecha_final_vencimiento`: formato `YYYY-MM-DD`
- `prefijos`: uno o varios prefijos
  - Repetido: `prefijos=PRU&prefijos=FV`
  - O por comas: `prefijos=PRU,FV`
- `numero`: número del documento (entero)
- `terceros`: ids de terceros
  - Repetido: `terceros=10&terceros=11`
  - O por comas: `terceros=10,11`
- `formas_pago`: ids de forma de pago
- `vendedores`: ids de vendedor
- `ciudades`: ids de ciudad
- `descripcion`: texto libre (busca en observaciones/documento externo)
- `mostrar_facturas`: `true|false` (default: `true`)
- `mostrar_notas_credito`: `true|false` (default: `true`)
- `modo`: `historico` o `cartera`
  - `historico`: muestra también documentos con saldo 0
  - `cartera`: solo documentos con saldo > 0

---

## Ejemplos con parámetros adicionales

### Consulta en modo cartera filtrando por prefijos y terceros

```text
https://TU_HOST/api/cxc/informe/movimiento/?fecha_inicial=2026-01-01&fecha_final=2026-04-15&prefijos=PRU,FV&terceros=15,20&mostrar_facturas=true&mostrar_notas_credito=true&modo=cartera
```

### Consulta solo facturas, con rango de vencimiento

```text
https://TU_HOST/api/cxc/informe/movimiento/?fecha_inicial=2026-01-01&fecha_final=2026-04-15&fecha_inicial_vencimiento=2026-02-01&fecha_final_vencimiento=2026-04-30&mostrar_facturas=true&mostrar_notas_credito=false&modo=historico
```

### PDF relación por tipo filtrando por vendedor, ciudad y forma de pago

```text
https://TU_HOST/api/cxc/informe/movimiento-inf-relacion-tipo/?fecha_inicial=2026-01-01&fecha_final=2026-04-15&vendedores=4,8&ciudades=3&formas_pago=1,2&mostrar_facturas=true&mostrar_notas_credito=true&modo=historico
```
