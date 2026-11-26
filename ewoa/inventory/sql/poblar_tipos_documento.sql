-- Script SQL para poblar la tabla inp_tipo_documento con datos maestros.
-- Idempotente: inserta faltantes y sincroniza campos clave en conflicto.
-- BD en blanco:
--   - documento externo requerido (1): FCP, NCP, NDP, DS (clases 4-7)
--   - tipo operación DIAN: oculto en movimiento (FALSE) y autoasignado Estándar (10)
--     en FEP/NCV/NDV/DS
--   - SEP: tras CO, antes de CONK (clase Separado / compromete inventario)
--   - CONK y REM: tras CO, antes de SICXC (orden de id al sembrar tenant vacío)
--   - FEP y REM: kit_generar_consumo activo → CONK (UPDATE al final)
--   - SINV: Saldos Iniciales (mismo perfil que AJE, entrada inventario)

INSERT INTO inp_tipo_documento (
    uuid,
    codigo,
    descripcion,
    naturaleza,
    activo,
    clase_documento,
    afecta_inventario,
    requiere_cantidad,
    toma_costo_promedio,
    control_precio_venta,
    es_documento_electronico,
    kit_generar_consumo,
    cab_req_forma_pago,
    cab_req_tercero,
    cab_req_dir_despacho,
    cab_req_patron_contable,
    cab_req_documento_externo,
    cab_req_vendedor,
    cab_req_inc_bolsa,
    inc_bolsa_cantidad_sugerir,
    cab_req_flete,
    cab_req_domicilio,
    cab_req_orden_de_compra,
    cab_req_contrato,
    cab_req_observacion,
    det_req_tarifa_iva,
    det_req_tarifa_impoconsumo,
    det_req_descuento_porcentaje,
    det_req_descuento_dinero,
    det_req_vendedor,
    det_req_centro_de_costo,
    det_req_tercero01,
    det_req_observacion,
    cab_req_operador_crediticio,
    modo_interfaz_cxc,
    modo_interfaz_cxp,
    modo_interfaz_contabilidad,
    cab_req_propina,
    mostrar_en_accesos_rapidos_facturacion,
    mostrar_en_transacciones_facturacion,
    compromete_inventario,
    mostrar_tipo_operacion_dian_en_movimiento,
    created_at,
    updated_at
) VALUES
    -- AJE - Ajuste Entrada Inventarios
    ('7b4a045d-4a0e-4de6-9490-cc2cb9f2f001'::uuid, 'AJE', 'Ajuste Entrada Inventarios', 'E', TRUE, 10, TRUE, TRUE, TRUE, FALSE, FALSE, FALSE, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, FALSE, FALSE, FALSE, FALSE, NOW(), NOW()),
    -- SINV - Saldos Iniciales inventario
    ('7b4a045d-4a0e-4de6-9490-cc2cb9f2f011'::uuid, 'SINV', 'Saldos Iniciales', 'E', TRUE, 10, TRUE, TRUE, TRUE, FALSE, FALSE, FALSE, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, FALSE, FALSE, FALSE, FALSE, NOW(), NOW()),
    -- AJS - Ajuste Salida Inventarios
    ('7b4a045d-4a0e-4de6-9490-cc2cb9f2f002'::uuid, 'AJS', 'Ajuste Salida Inventarios', 'S', TRUE, 10, TRUE, TRUE, TRUE, FALSE, FALSE, FALSE, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, FALSE, FALSE, FALSE, FALSE, NOW(), NOW()),
    -- TRB - Traslado Entre Bodegas
    ('7b4a045d-4a0e-4de6-9490-cc2cb9f2f003'::uuid, 'TRB', 'Traslado Entre Bodegas', 'T', TRUE, 10, TRUE, TRUE, TRUE, FALSE, FALSE, FALSE, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, FALSE, FALSE, FALSE, FALSE, NOW(), NOW()),
    -- FEP - Factura de Venta Electrónica (pago múltiple)
    ('7b4a045d-4a0e-4de6-9490-cc2cb9f2f004'::uuid, 'FEP', 'Factura de Venta Electrónica', 'S', TRUE, 1, TRUE, TRUE, TRUE, TRUE, FALSE, FALSE, 2, 1, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 1, 0, 2, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, FALSE, FALSE, FALSE, FALSE, NOW(), NOW()),
    -- NCV - Nota Crédito FV Electrónica
    ('7b4a045d-4a0e-4de6-9490-cc2cb9f2f005'::uuid, 'NCV', 'Nota Crédito FV Electrónica', 'E', TRUE, 2, TRUE, TRUE, TRUE, TRUE, TRUE, FALSE, 1, 1, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 1, 0, 2, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, FALSE, FALSE, FALSE, FALSE, NOW(), NOW()),
    -- NDV - Nota Débito FV Electrónica
    ('7b4a045d-4a0e-4de6-9490-cc2cb9f2f006'::uuid, 'NDV', 'Nota Débito FV Electrónica', 'S', TRUE, 3, TRUE, TRUE, TRUE, TRUE, TRUE, FALSE, 1, 1, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 1, 0, 2, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, FALSE, FALSE, FALSE, FALSE, NOW(), NOW()),
    -- FCP - Factura de Compra Proveedor (pago múltiple, interfaz CxP)
    ('7b4a045d-4a0e-4de6-9490-cc2cb9f2f007'::uuid, 'FCP', 'Factura de Compra Proveedor', 'E', TRUE, 4, TRUE, TRUE, FALSE, FALSE, FALSE, FALSE, 2, 1, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 0, 2, 0, 0, 0, 0, 0, 0, 1, 0, 0, FALSE, FALSE, FALSE, FALSE, NOW(), NOW()),
    -- NCP - Nota Crédito Proveedores
    ('7b4a045d-4a0e-4de6-9490-cc2cb9f2f008'::uuid, 'NCP', 'Nota Crédito Proveedores', 'S', TRUE, 5, TRUE, TRUE, FALSE, FALSE, FALSE, FALSE, 1, 1, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 0, 2, 0, 0, 0, 0, 0, 0, 1, 0, 0, FALSE, FALSE, FALSE, FALSE, NOW(), NOW()),
    -- NDP - Nota Débito Proveedores
    ('7b4a045d-4a0e-4de6-9490-cc2cb9f2f009'::uuid, 'NDP', 'Nota Débito Proveedores', 'E', TRUE, 6, TRUE, TRUE, FALSE, FALSE, FALSE, FALSE, 1, 1, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 0, 2, 0, 0, 0, 0, 0, 0, 1, 0, 0, FALSE, FALSE, FALSE, FALSE, NOW(), NOW()),
    -- DS - Documento Soporte No Obligados
    ('7b4a045d-4a0e-4de6-9490-cc2cb9f2f00a'::uuid, 'DS', 'Documento Soporte No Obligados', 'E', TRUE, 7, TRUE, TRUE, FALSE, FALSE, TRUE, FALSE, 1, 1, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, FALSE, FALSE, FALSE, FALSE, NOW(), NOW()),
    -- NAD - Nota de Ajuste Documento Soporte
    ('7b4a045d-4a0e-4de6-9490-cc2cb9f2f00b'::uuid, 'NAD', 'Nota de Ajuste Documento Soporte', 'S', TRUE, 8, TRUE, TRUE, FALSE, FALSE, TRUE, FALSE, 1, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, FALSE, FALSE, FALSE, FALSE, NOW(), NOW()),
    -- CO - Cotización de Venta
    ('7b4a045d-4a0e-4de6-9490-cc2cb9f2f00c'::uuid, 'CO', 'Cotización de Venta', 'S', TRUE, 15, FALSE, TRUE, TRUE, TRUE, FALSE, FALSE, 0, 2, 0, 0, 0, 2, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, FALSE, FALSE, FALSE, TRUE, NOW(), NOW()),
    -- CONK - Consumo Kits (salida inventario / explosión kits)
    ('7b4a045d-4a0e-4de6-9490-cc2cb9f2f00d'::uuid, 'CONK', 'Consumo Kits', 'S', TRUE, 10, TRUE, TRUE, TRUE, FALSE, FALSE, FALSE, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, FALSE, FALSE, FALSE, FALSE, NOW(), NOW()),
    -- REM - Remisión Venta
    ('7b4a045d-4a0e-4de6-9490-cc2cb9f2f00e'::uuid, 'REM', 'Remisión Venta', 'S', TRUE, 17, TRUE, TRUE, TRUE, TRUE, FALSE, TRUE, 2, 1, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 1, 1, 0, 2, 0, 0, 0, 0, 0, 0, 0, 0, 0, FALSE, FALSE, FALSE, FALSE, NOW(), NOW()),
    -- SICXC - Saldo Inicial CxC (sin inventario, sin ítems, consecutivo por bodega)
    ('7b4a045d-4a0e-4de6-9490-cc2cb9f2f00f'::uuid, 'SICXC', 'Saldo Inicial CxC', 'S', TRUE, 18, FALSE, FALSE, FALSE, FALSE, FALSE, FALSE, 0, 1, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 2, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, FALSE, FALSE, FALSE, FALSE, NOW(), NOW()),
    -- SICXP - Saldo Inicial CxP (sin inventario, sin ítems, consecutivo por bodega)
    ('7b4a045d-4a0e-4de6-9490-cc2cb9f2f010'::uuid, 'SICXP', 'Saldo Inicial CxP', 'E', TRUE, 19, FALSE, FALSE, FALSE, FALSE, FALSE, FALSE, 0, 1, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 2, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, FALSE, FALSE, FALSE, FALSE, NOW(), NOW())
ON CONFLICT (codigo) DO UPDATE SET
    afecta_inventario = EXCLUDED.afecta_inventario,
    toma_costo_promedio = EXCLUDED.toma_costo_promedio,
    control_precio_venta = EXCLUDED.control_precio_venta,
    es_documento_electronico = EXCLUDED.es_documento_electronico,
    cab_req_forma_pago = EXCLUDED.cab_req_forma_pago,
    cab_req_observacion = EXCLUDED.cab_req_observacion,
    modo_interfaz_cxc = EXCLUDED.modo_interfaz_cxc,
    modo_interfaz_cxp = EXCLUDED.modo_interfaz_cxp,
    cab_req_documento_externo = EXCLUDED.cab_req_documento_externo,
    mostrar_tipo_operacion_dian_en_movimiento =
        EXCLUDED.mostrar_tipo_operacion_dian_en_movimiento,
    det_req_descuento_porcentaje = EXCLUDED.det_req_descuento_porcentaje,
    det_req_descuento_dinero = EXCLUDED.det_req_descuento_dinero,
    updated_at = NOW();

-- SEP — maestro Separado (compromete_inventario no está en el INSERT masivo anterior).
INSERT INTO inp_tipo_documento (
    uuid,
    codigo,
    descripcion,
    naturaleza,
    activo,
    clase_documento,
    afecta_inventario,
    compromete_inventario,
    requiere_cantidad,
    toma_costo_promedio,
    control_precio_venta,
    es_documento_electronico,
    kit_generar_consumo,
    cab_req_forma_pago,
    cab_req_tercero,
    cab_req_dir_despacho,
    cab_req_patron_contable,
    cab_req_documento_externo,
    cab_req_vendedor,
    cab_req_inc_bolsa,
    inc_bolsa_cantidad_sugerir,
    cab_req_flete,
    cab_req_domicilio,
    cab_req_orden_de_compra,
    cab_req_contrato,
    cab_req_observacion,
    det_req_tarifa_iva,
    det_req_tarifa_impoconsumo,
    det_req_descuento_porcentaje,
    det_req_descuento_dinero,
    det_req_vendedor,
    det_req_centro_de_costo,
    det_req_tercero01,
    det_req_observacion,
    cab_req_operador_crediticio,
    modo_interfaz_cxc,
    modo_interfaz_cxp,
    modo_interfaz_contabilidad,
    cab_req_propina,
    mostrar_en_accesos_rapidos_facturacion,
    mostrar_en_transacciones_facturacion,
    mostrar_tipo_operacion_dian_en_movimiento,
    created_at,
    updated_at
) VALUES (
    '8c1a045d-4a0e-4de6-9490-cc2cb9f2f001'::uuid,
    'SEP',
    'Separado POS',
    'S',
    TRUE,
    22,
    FALSE,
    TRUE,
    TRUE,
    FALSE,
    TRUE,
    FALSE,
    FALSE,
    2,
    1,
    0,
    0,
    0,
    1,
    0,
    0,
    0,
    0,
    0,
    0,
    0,
    1,
    2,
    0,
    1,
    0,
    0,
    0,
    0,
    0,
    0,
    0,
    0,
    0,
    FALSE,
    FALSE,
    FALSE,
    NOW(),
    NOW()
)
ON CONFLICT (codigo) DO UPDATE SET
    descripcion = EXCLUDED.descripcion,
    clase_documento = EXCLUDED.clase_documento,
    afecta_inventario = EXCLUDED.afecta_inventario,
    compromete_inventario = EXCLUDED.compromete_inventario,
    toma_costo_promedio = EXCLUDED.toma_costo_promedio,
    control_precio_venta = EXCLUDED.control_precio_venta,
    cab_req_vendedor = EXCLUDED.cab_req_vendedor,
    cab_req_observacion = EXCLUDED.cab_req_observacion,
    det_req_tarifa_iva = EXCLUDED.det_req_tarifa_iva,
    det_req_descuento_porcentaje = EXCLUDED.det_req_descuento_porcentaje,
    det_req_descuento_dinero = EXCLUDED.det_req_descuento_dinero,
    modo_interfaz_contabilidad = EXCLUDED.modo_interfaz_contabilidad,
    updated_at = NOW();

-- Tipo de operación DIAN apagado en movimiento pero autoasignado (Estándar = código 10).
-- Solo maestros de venta/soporte electrónico (clases 1, 2, 3, 7).
UPDATE inp_tipo_documento td
SET
    tipo_operacion_dian_id = op.id,
    mostrar_tipo_operacion_dian_en_movimiento = FALSE
FROM ttp_dian_tipos_de_operacion op
WHERE op.codigo = '10'
  AND td.codigo IN ('FEP', 'NCV', 'NDV', 'DS');

-- Consumo de kits: maestros FEP y REM → CONK (no pisa kit_tipo_documento del tenant).
UPDATE inp_tipo_documento venta
SET
    kit_generar_consumo = TRUE,
    kit_tipo_documento_id = conk.id,
    updated_at = NOW()
FROM inp_tipo_documento conk
WHERE conk.codigo = 'CONK'
  AND venta.codigo IN ('FEP', 'REM')
  AND venta.activo = TRUE
  AND venta.kit_tipo_documento_id IS NULL;

-- Menú Facturación tenant nuevo (clásico). Retail/restaurante ajusta vía 0134/servicios.
UPDATE inp_tipo_documento
SET mostrar_en_transacciones_facturacion = TRUE,
    updated_at = NOW()
WHERE UPPER(TRIM(codigo)) IN ('FEP', 'NCV', 'NDV', 'FCP', 'DS');

UPDATE inp_tipo_documento
SET mostrar_en_accesos_rapidos_facturacion = TRUE,
    updated_at = NOW()
WHERE UPPER(TRIM(codigo)) IN ('FEP', 'FCP');
