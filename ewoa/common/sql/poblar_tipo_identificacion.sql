-- Script SQL para poblar la tabla ttp_dian_tipo_identificacion con datos oficiales de la DIAN
-- Datos maestros de Tipos de Identificación DIAN Colombia
-- Ejecutar después de las migraciones

-- Insertar datos oficiales DIAN
INSERT INTO ttp_dian_tipo_identificacion (descripcion, codigo_dian, requiere_nombre_completo, reportar_direccion, faclatam_id, activo, created_at, updated_at) VALUES
('Registro civil', '11', TRUE, TRUE, 1, TRUE, NOW(), NOW()),
('Tarjeta de identidad', '12', TRUE, TRUE, 2, TRUE, NOW(), NOW()),
('Cédula de ciudadanía', '13', TRUE, TRUE, 3, TRUE, NOW(), NOW()),
('Tarjeta de extranjería', '21', TRUE, TRUE, 4, TRUE, NOW(), NOW()),
('Cédula de extranjería', '22', TRUE, TRUE, 5, TRUE, NOW(), NOW()),
('NIT', '31', FALSE, TRUE, 6, TRUE, NOW(), NOW()),
('Pasaporte', '41', TRUE, TRUE, 7, TRUE, NOW(), NOW()),
('Documento de identificación extranjero', '42', TRUE, TRUE, 8, TRUE, NOW(), NOW()),
('NIT de otro país', '50', FALSE, TRUE, 9, TRUE, NOW(), NOW()),
('NUIP *', '91', TRUE, TRUE, 10, TRUE, NOW(), NOW()),
('PEP (Permiso Especial de Permanencia)', '47', TRUE, TRUE, 11, TRUE, NOW(), NOW()),
('PPT (Permiso Protección Temporal)', '48', TRUE, TRUE, 12, TRUE, NOW(), NOW())
ON CONFLICT (descripcion) DO UPDATE SET 
    codigo_dian = EXCLUDED.codigo_dian,
    requiere_nombre_completo = EXCLUDED.requiere_nombre_completo,
    reportar_direccion = EXCLUDED.reportar_direccion,
    faclatam_id = EXCLUDED.faclatam_id,
    activo = EXCLUDED.activo,
    updated_at = NOW();

-- Mensaje de confirmación
DO $$
BEGIN
    RAISE NOTICE 'Datos de Tipos de Identificación DIAN cargados exitosamente';
END $$;

