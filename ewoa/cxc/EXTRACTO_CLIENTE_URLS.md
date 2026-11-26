# Extracto cliente CxC - URLs de prueba

Ruta base del endpoint:

`/api/cxc/informe/extracto-cliente/`

> Reemplaza `https://TU_HOST` por tu dominio o entorno local.

---

## 1) Consulta JSON (extracto de cartera)

```text
https://TU_HOST/api/cxc/informe/extracto-cliente/?anio_inicial=2026&mes_inicial=1&anio_final=2026&mes_final=4
```

## 2) PDF clientes con saldo pendiente

```text
https://TU_HOST/api/cxc/informe/extracto-cliente/?anio_inicial=2026&mes_inicial=1&anio_final=2026&mes_final=4&imprimir=true&presentacion=clientes
```

## 3) PDF detalle cliente - factura

```text
https://TU_HOST/api/cxc/informe/extracto-cliente/?anio_inicial=2026&mes_inicial=1&anio_final=2026&mes_final=4&imprimir=true&presentacion=cliente-factura
```

## 4) PDF pagos y abonos aplicados

```text
https://TU_HOST/api/cxc/informe/extracto-cliente/?anio_inicial=2026&mes_inicial=1&anio_final=2026&mes_final=4&imprimir=true&presentacion=pagos-abonos
```

## 5) PDF extracto completo por cliente

```text
https://TU_HOST/api/cxc/informe/extracto-cliente/?anio_inicial=2026&mes_inicial=1&anio_final=2026&mes_final=4&imprimir=true&presentacion=completo
```

---

## Parámetros que recibe el endpoint

### Requeridos

- `anio_inicial`: número (ej. `2026`)
- `mes_inicial`: número de 1 a 12
- `anio_final`: número
- `mes_final`: número de 1 a 12

### Opcionales de filtro

- `tercero`: id del tercero (cliente)
- `bodega`: id de bodega (se usa su prefijo)
- `tipo_tercero`: id del tipo de tercero

### Opcionales para impresión

- `imprimir`: `true|false` (si es `true`, retorna PDF)
- `presentacion`: `clientes`, `cliente-factura`, `pagos-abonos`, `completo`
- `numero_factura`: entero (solo aplica en `presentacion=pagos-abonos`)

---

## Ejemplos con filtros

### JSON por cliente y bodega

```text
https://TU_HOST/api/cxc/informe/extracto-cliente/?anio_inicial=2026&mes_inicial=1&anio_final=2026&mes_final=4&tercero=25&bodega=3
```

### PDF cliente-factura por tipo de tercero

```text
https://TU_HOST/api/cxc/informe/extracto-cliente/?anio_inicial=2026&mes_inicial=1&anio_final=2026&mes_final=4&tipo_tercero=2&imprimir=true&presentacion=cliente-factura
```

### PDF pagos-abonos de una factura puntual

```text
https://TU_HOST/api/cxc/informe/extracto-cliente/?anio_inicial=2026&mes_inicial=1&anio_final=2026&mes_final=4&imprimir=true&presentacion=pagos-abonos&numero_factura=25167
```
