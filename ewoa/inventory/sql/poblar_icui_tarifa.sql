-- Script SQL para poblar la tabla ttp_dian_icui_tarifa con datos maestros
-- Datos maestros de Tarifas ICUI DIAN Colombia
-- Ejecutar después de las migraciones

-- Insertar datos de tarifas ICUI DIAN
INSERT INTO ttp_dian_icui_tarifa (anio, tarifa, activo, created_at, updated_at) VALUES
(2024, 15.00, TRUE, NOW(), NOW()),
(2025, 20.00, TRUE, NOW(), NOW()),
(2026, 21.03, TRUE, NOW(), NOW())
ON CONFLICT (anio) DO UPDATE SET 
    tarifa = EXCLUDED.tarifa,
    activo = EXCLUDED.activo,
    updated_at = NOW();

-- Mensaje de confirmación
DO $$
BEGIN
    RAISE NOTICE 'Datos de Tarifas ICUI DIAN cargados exitosamente';
END $$;
