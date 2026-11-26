-- Script SQL para poblar la tabla ttp_dian_ibua_tarifa con datos maestros
-- Datos maestros de Tarifas IBUA DIAN Colombia
-- Ejecutar después de las migraciones y después de poblar_ibua_impuesto

-- Verificar si ya existen datos antes de insertar
DO $$
BEGIN
    -- Verificar si ya existen registros
    IF (SELECT COUNT(*) FROM ttp_dian_ibua_tarifa) >= 9 THEN
        RAISE NOTICE 'Los datos de Tarifas IBUA DIAN ya están cargados. Saltando población.';
    ELSE
        RAISE NOTICE 'Poblando tabla ttp_dian_ibua_tarifa con 9 registros maestros...';
        
        -- Insertar datos de tarifas IBUA DIAN
        -- Usar subconsulta para obtener el ID del rango IBUA basado en el orden
        INSERT INTO ttp_dian_ibua_tarifa (anio, ibua_rango_gramo_id, tarifa, activo, created_at, updated_at) VALUES
        -- 2024
        (2024, (SELECT id FROM ttp_dian_ibua_impuesto WHERE orden = 1), 0.00, TRUE, NOW(), NOW()),
        (2024, (SELECT id FROM ttp_dian_ibua_impuesto WHERE orden = 2), 28.00, TRUE, NOW(), NOW()),
        (2024, (SELECT id FROM ttp_dian_ibua_impuesto WHERE orden = 3), 55.00, TRUE, NOW(), NOW()),
        -- 2025
        (2025, (SELECT id FROM ttp_dian_ibua_impuesto WHERE orden = 1), 0.00, TRUE, NOW(), NOW()),
        (2025, (SELECT id FROM ttp_dian_ibua_impuesto WHERE orden = 2), 38.00, TRUE, NOW(), NOW()),
        (2025, (SELECT id FROM ttp_dian_ibua_impuesto WHERE orden = 3), 65.00, TRUE, NOW(), NOW()),
        -- 2026
        (2026, (SELECT id FROM ttp_dian_ibua_impuesto WHERE orden = 1), 0.00, TRUE, NOW(), NOW()),
        (2026, (SELECT id FROM ttp_dian_ibua_impuesto WHERE orden = 2), 39.96, TRUE, NOW(), NOW()),
        (2026, (SELECT id FROM ttp_dian_ibua_impuesto WHERE orden = 3), 68.36, TRUE, NOW(), NOW())
        ON CONFLICT (anio, ibua_rango_gramo_id) DO UPDATE SET 
            tarifa = EXCLUDED.tarifa,
            activo = EXCLUDED.activo,
            updated_at = NOW();
        
        RAISE NOTICE 'Datos de Tarifas IBUA DIAN cargados exitosamente (9 registros)';
    END IF;
END $$;
