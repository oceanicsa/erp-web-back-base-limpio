-- Script SQL para poblar la tabla ttp_dian_ibua_impuesto con datos maestros
-- Datos maestros de Rangos de Gramos IBUA DIAN Colombia
-- Ejecutar después de las migraciones

-- Verificar si ya existen datos antes de insertar
DO $$
BEGIN
    -- Verificar si ya existen registros
    IF (SELECT COUNT(*) FROM ttp_dian_ibua_impuesto) >= 3 THEN
        RAISE NOTICE 'Los datos de Rangos IBUA DIAN ya están cargados. Saltando población.';
    ELSE
        RAISE NOTICE 'Poblando tabla ttp_dian_ibua_impuesto con 3 registros maestros...';
        
        -- Insertar datos de rangos IBUA DIAN
        INSERT INTO ttp_dian_ibua_impuesto (orden, descripcion, activo, created_at, updated_at) VALUES
        (1, 'Menor a 6 gr', TRUE, NOW(), NOW()),
        (2, 'Mayor o igual a 6 gr y menor a 10 gr', TRUE, NOW(), NOW()),
        (3, 'Mayor o igual a 10 gr', TRUE, NOW(), NOW())
        ON CONFLICT (orden) DO UPDATE SET 
            descripcion = EXCLUDED.descripcion,
            activo = EXCLUDED.activo,
            updated_at = NOW();
        
        RAISE NOTICE 'Datos de Rangos IBUA DIAN cargados exitosamente (3 registros)';
    END IF;
END $$;
