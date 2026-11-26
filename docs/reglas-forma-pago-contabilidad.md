# Reglas de forma de pago — contabilidad automática (FV / FC)

> Parametrización en `ttp_forma_pago_cuenta_contable` y ejecución en el motor v1.  
> Comando para cargar plantillas en tenant: `python manage.py poblar_forma_pago_cuenta_contable`  
> Código plantillas: `ewoa/contabilidad/constants/forma_pago_cuenta_contable_defaults.py`  
> Motor ejecución: `ewoa/contabilidad/services/motor_reglas_contables/forma_pago_reglas_v1.py`

---

## 1. Reglas por defecto (plantillas al poblar)

Cada forma de pago del catálogo se cruza con **FV** (clase 1) y **FC** (clase 4).  
La **naturaleza D/C** del movimiento no se guarda en la tabla: la calcula el motor con `naturaleza_movimiento_por_clase(clase_documento)` (cobro FV → Débito en tesorería/cartera; pago FC → Crédito).

### Cuentas PUC de referencia

| Código | Descripción |
|--------|-------------|
| `112005` | Bancos (en diagramas de negocio a veces aparece `111005`; en PUC Oceanic se usa `112005`) |
| `110505` | Caja general |
| `130505` | Clientes nacionales (cartera FV — crédito) |
| `220505` | Proveedores nacionales (CxP FC — crédito) |

### Tabla de reglas por defecto

| Forma de pago (catálogo) | FV — cuenta | FC — cuenta |
|--------------------------|-------------|-------------|
| Transferencia Ahoros / Transferencia Crédito | `112005` Bancos | `112005` Bancos |
| Tarjeta Débito | `112005` Bancos | `112005` Bancos |
| Tarjeta Crédito | `112005` Bancos | `112005` Bancos |
| Efectivo | `110505` Caja general | `110505` Caja general |
| Crédito | `130505` Clientes | `220505` Proveedores |
| Consignación bancaria | `112005` Bancos | `112005` Bancos |
| Nequi | `112005` Bancos | `112005` Bancos |
| QR | `112005` Bancos | `112005` Bancos |

**Total plantillas:** 8 formas × 2 clases = **16 registros** en `ttp_forma_pago_cuenta_contable`.

### Naturaleza del movimiento (motor)

| Clase | Documento | Naturaleza en cuenta forma de pago |
|-------|-----------|-------------------------------------|
| FV (1) | Factura venta | **Débito** (cobro: aumenta caja o cartera) |
| FC (4) | Factura compra | **Crédito** (pago: disminuye caja o banco) |

> La contrapartida (líneas de **proceso** por tipo de inventario) usa la naturaleza opuesta para cuadrar el asiento.

---

## 2. Origen del dato en el documento

| `cab_req_forma_pago` (tipo doc) | Origen | Valor contable |
|---------------------------------|--------|----------------|
| **Si único (1)** | `inm_documento.forma_de_pago` | `inm_documento.tot_gran_total` |
| **Si múltiple (2)** | Cada fila `inm_documento_pago` | `inm_documento_pago.valor_pago` |
| **No (0)** / compatibilidad | Cabecera o primer pago | Total o valor del pago |

Validaciones del motor:

- Sin forma de pago → `CTBEVT_001`
- Sin parametrización `[forma_pago × clase_documento]` → `CTBEVT_002` (mensaje incluye **FPPUC_003**)
- Suma de pagos ≠ total documento (múltiple) → `CTBEVT_011`
- Línea de pago con valor ≤ 0 → `CTBEVT_012`

---

## 3. Qué hace el motor hoy (implementado)

Archivo: `forma_pago_reglas_v1.py`, integrado en `MotorReglasInventarioV1.generar_lineas()`.

1. Resuelve una o más **aplicaciones** de forma de pago (según tabla anterior).
2. Por cada aplicación, busca cuenta en `ttp_forma_pago_cuenta_contable`.
3. Genera **una línea contable por línea de pago** (mismo `DocumentoCt`, varias líneas ítem).
4. Añade líneas de **proceso** agregadas por `tipo_inventario` (`TipoInventarioCuentaContable.cuenta_contable_proceso`).
5. Valida que débitos = créditos (`CTBEVT_010`).
6. Trazabilidad: observaciones del ítem incluyen `pago_id` y `fp_id` cuando aplica.

**Pendiente respecto a la HU de negocio (fases posteriores):**

- Estado **`PENDIENTE_CONTABILIDAD`** (`estado_interfaz_contabilidad = 2`) y notificación WebSocket al **usuario del documento** (`NOTIFICACION`, warning). Ver [notificaciones-websocket-usuario.md](./notificaciones-websocket-usuario.md).
- Un `DocumentoCt` independiente por cada línea de pago (hoy: un asiento con N líneas).
- Bloque **terceros / retenciones** — ver [reglas-terceros-contabilidad.md](./reglas-terceros-contabilidad.md).
- Centro de costo en línea FP cuando `requiere_centro_costo` en la cuenta (spec incompleta).

---

## 4. Relación con otros bloques de reglas

El motor de inventario v1 se compone de **extractores en cadena**:

| Orden | Bloque | Parametrización | Estado motor v1 |
|-------|--------|-----------------|-----------------|
| 1 | **Forma de pago** | `ttp_forma_pago_cuenta_contable` | **Implementado** (`forma_pago_reglas_v1.py`) |
| 2 | **Terceros / retenciones** | `inp_tipo_inventario_retencion_cuenta_contable` | **Implementado** (`terceros_reglas_v1.py`) |
| 3 | **Tipo inventario / proceso** | `ttp_tipo_inventario_cuenta_contable` (+ plantillas IVA en defaults) | **Parcial** — solo `cuenta_contable_proceso` agregada; sin IVA/INC por línea |

**Hay que actualizar el motor** cuando se amplíe **tipo inventario** (tarifas IVA, costo de venta, inventario). Las plantillas por defecto están en:

- `ewoa/contabilidad/constants/tipo_inventario_cuenta_contable_defaults.py`
- Comando: `python manage.py poblar_tipo_inventario_cuenta_contable`

---

## 5. API y mantenimiento

| Recurso | Ruta |
|---------|------|
| CRUD parametrización | `/api/contabilidad/forma-pago-cuenta-contable/` |
| Poblar plantillas | `POST` vía comando `poblar_forma_pago_cuenta_contable` |

Errores API parametrización: prefijo **FPPUC_001–006**.  
Errores consumidor contable: prefijo **CTBEVT_xxx** (regla `002` alinea mensaje con FPPUC_003).

---

## 6. Tests

```bash
docker compose -f testing.local.yml -p erp-web-back-dev exec django \
  python -m pytest ewoa/contabilidad/tests/test_motor_forma_pago_reglas_v1.py -q

docker compose -f testing.local.yml -p erp-web-back-dev exec django \
  python -m pytest ewoa/contabilidad/tests/test_poblar_forma_pago_cuenta_contable.py -q
```

---

*Última actualización: 2026-06-24 — ejecución forma de pago v1 (pago único y múltiple).*
