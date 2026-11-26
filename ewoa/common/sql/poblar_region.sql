-- Script SQL para poblar la tabla ttp_region con datos maestros
-- Datos maestros de Regiones (Departamentos de Colombia)
-- Ejecutar después de poblar países

-- Insertar datos de regiones/departamentos de Colombia
INSERT INTO ttp_region (pais_id, descripcion, faclatam_id, activo, created_at, updated_at) VALUES
((SELECT id FROM ttp_pais WHERE descripcion = 'COLOMBIA'), 'Amazonas', 1, TRUE, NOW(), NOW()),
((SELECT id FROM ttp_pais WHERE descripcion = 'COLOMBIA'), 'Antioquia', 2, TRUE, NOW(), NOW()),
((SELECT id FROM ttp_pais WHERE descripcion = 'COLOMBIA'), 'Arauca', 3, TRUE, NOW(), NOW()),
((SELECT id FROM ttp_pais WHERE descripcion = 'COLOMBIA'), 'Atlántico', 4, TRUE, NOW(), NOW()),
((SELECT id FROM ttp_pais WHERE descripcion = 'COLOMBIA'), 'Bogotá', 5, TRUE, NOW(), NOW()),
((SELECT id FROM ttp_pais WHERE descripcion = 'COLOMBIA'), 'Bolívar', 6, TRUE, NOW(), NOW()),
((SELECT id FROM ttp_pais WHERE descripcion = 'COLOMBIA'), 'Boyacá', 7, TRUE, NOW(), NOW()),
((SELECT id FROM ttp_pais WHERE descripcion = 'COLOMBIA'), 'Caldas', 8, TRUE, NOW(), NOW()),
((SELECT id FROM ttp_pais WHERE descripcion = 'COLOMBIA'), 'Caquetá', 9, TRUE, NOW(), NOW()),
((SELECT id FROM ttp_pais WHERE descripcion = 'COLOMBIA'), 'Casanare', 10, TRUE, NOW(), NOW()),
((SELECT id FROM ttp_pais WHERE descripcion = 'COLOMBIA'), 'Cauca', 11, TRUE, NOW(), NOW()),
((SELECT id FROM ttp_pais WHERE descripcion = 'COLOMBIA'), 'Cesar', 12, TRUE, NOW(), NOW()),
((SELECT id FROM ttp_pais WHERE descripcion = 'COLOMBIA'), 'Chocó', 13, TRUE, NOW(), NOW()),
((SELECT id FROM ttp_pais WHERE descripcion = 'COLOMBIA'), 'Córdoba', 14, TRUE, NOW(), NOW()),
((SELECT id FROM ttp_pais WHERE descripcion = 'COLOMBIA'), 'Cundinamarca', 15, TRUE, NOW(), NOW()),
((SELECT id FROM ttp_pais WHERE descripcion = 'COLOMBIA'), 'Guainía', 16, TRUE, NOW(), NOW()),
((SELECT id FROM ttp_pais WHERE descripcion = 'COLOMBIA'), 'Guaviare', 17, TRUE, NOW(), NOW()),
((SELECT id FROM ttp_pais WHERE descripcion = 'COLOMBIA'), 'Huila', 18, TRUE, NOW(), NOW()),
((SELECT id FROM ttp_pais WHERE descripcion = 'COLOMBIA'), 'La Guajira', 19, TRUE, NOW(), NOW()),
((SELECT id FROM ttp_pais WHERE descripcion = 'COLOMBIA'), 'Magdalena', 20, TRUE, NOW(), NOW()),
((SELECT id FROM ttp_pais WHERE descripcion = 'COLOMBIA'), 'Meta', 21, TRUE, NOW(), NOW()),
((SELECT id FROM ttp_pais WHERE descripcion = 'COLOMBIA'), 'Nariño', 22, TRUE, NOW(), NOW()),
((SELECT id FROM ttp_pais WHERE descripcion = 'COLOMBIA'), 'Norte de Santander', 23, TRUE, NOW(), NOW()),
((SELECT id FROM ttp_pais WHERE descripcion = 'COLOMBIA'), 'Putumayo', 24, TRUE, NOW(), NOW()),
((SELECT id FROM ttp_pais WHERE descripcion = 'COLOMBIA'), 'Quindío', 25, TRUE, NOW(), NOW()),
((SELECT id FROM ttp_pais WHERE descripcion = 'COLOMBIA'), 'Risaralda', 26, TRUE, NOW(), NOW()),
((SELECT id FROM ttp_pais WHERE descripcion = 'COLOMBIA'), 'San Andrés y Providencia', 27, TRUE, NOW(), NOW()),
((SELECT id FROM ttp_pais WHERE descripcion = 'COLOMBIA'), 'Santander', 28, TRUE, NOW(), NOW()),
((SELECT id FROM ttp_pais WHERE descripcion = 'COLOMBIA'), 'Sucre', 29, TRUE, NOW(), NOW()),
((SELECT id FROM ttp_pais WHERE descripcion = 'COLOMBIA'), 'Tolima', 30, TRUE, NOW(), NOW()),
((SELECT id FROM ttp_pais WHERE descripcion = 'COLOMBIA'), 'Valle del Cauca', 31, TRUE, NOW(), NOW()),
((SELECT id FROM ttp_pais WHERE descripcion = 'COLOMBIA'), 'Vaupés', 32, TRUE, NOW(), NOW()),
((SELECT id FROM ttp_pais WHERE descripcion = 'COLOMBIA'), 'Vichada', 33, TRUE, NOW(), NOW())
ON CONFLICT (descripcion) DO UPDATE SET 
    pais_id = EXCLUDED.pais_id,
    faclatam_id = EXCLUDED.faclatam_id,
    activo = EXCLUDED.activo,
    updated_at = NOW();

-- Mensaje de confirmación
DO $$
BEGIN
    RAISE NOTICE 'Datos de Regiones (Departamentos de Colombia) cargados exitosamente';
END $$;

