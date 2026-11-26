-- Script SQL para poblar la tabla ttp_pais con datos maestros
-- Datos maestros de Países
-- Ejecutar después de las migraciones

-- Insertar datos de países
INSERT INTO ttp_pais (descripcion, codigo_dane, codigo_iso, faclatam_id, activo, created_at, updated_at) VALUES
('ARGENTINA', '63', 'AR', 12, TRUE, NOW(), NOW()),
('BRASIL', '105', 'BR', 31, TRUE, NOW(), NOW()),
('CHILE', '211', 'CL', 43, TRUE, NOW(), NOW()),
('CHINA', '86', 'CN', 44, TRUE, NOW(), NOW()),
('COLOMBIA', '169', 'CO', 46, TRUE, NOW(), NOW()),
('ESPAÑA', '245', 'ES', 64, TRUE, NOW(), NOW()),
('ESTADOS UNIDOS', '249', 'US', 65, TRUE, NOW(), NOW()),
('MEXICO', '493', 'MX', 150, TRUE, NOW(), NOW()),
('PANAMA', '580', 'PA', 175, TRUE, NOW(), NOW()),
('PERU', '589', 'PE', 178, TRUE, NOW(), NOW()),
('VENEZUELA', '850', 'VE', 243, TRUE, NOW(), NOW())
ON CONFLICT (descripcion) DO UPDATE SET 
    codigo_dane = EXCLUDED.codigo_dane,
    codigo_iso = EXCLUDED.codigo_iso,
    faclatam_id = EXCLUDED.faclatam_id,
    activo = EXCLUDED.activo,
    updated_at = NOW();

INSERT INTO inp_bodega (descripcion, prefijo, activo, created_at, updated_at) VALUES
('Principal', '01', TRUE, NOW(), NOW());

-- Mensaje de confirmación
DO $$
BEGIN
    RAISE NOTICE 'Datos de Países cargados exitosamente';
END $$;

