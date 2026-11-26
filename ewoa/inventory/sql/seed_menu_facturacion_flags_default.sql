-- Menú Facturación tenant nuevo (clásico). Retail/restaurante ajusta vía 0134/servicios.
UPDATE inp_tipo_documento
SET mostrar_en_transacciones_facturacion = TRUE,
    updated_at = NOW()
WHERE UPPER(TRIM(codigo)) IN ('FEP', 'NCV', 'NDV', 'FCP', 'DS');

UPDATE inp_tipo_documento
SET mostrar_en_accesos_rapidos_facturacion = TRUE,
    updated_at = NOW()
WHERE UPPER(TRIM(codigo)) IN ('FEP', 'FCP');
