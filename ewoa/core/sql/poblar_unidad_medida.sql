-- Script SQL para poblar la tabla inp_unidad_medida con datos maestros
-- Relaciona con inp_dian_unidad_cantidad (core_unidaddemedidadian) por descripción
-- Si hay múltiples coincidencias, toma el ID más pequeño

-- Insertar unidades de medida con su relación a DIAN
INSERT INTO inp_unidad_medida (codigo, descripcion, activo, created_at, updated_at, dian_unidad_id) VALUES
(
    'BOT', 
    'botella', 
    TRUE,
    NOW(),
    NOW(),
    (SELECT MIN(id) FROM core_unidaddemedidadian WHERE LOWER(descripcion) LIKE '%botella%')
),
(
    'CAJ', 
    'caja', 
    TRUE,
    NOW(),
    NOW(),
    (SELECT MIN(id) FROM core_unidaddemedidadian WHERE LOWER(descripcion) LIKE '%caja%')
),
(
    'CC', 
    'centímetro cúbico', 
    TRUE,
    NOW(),
    NOW(),
    (SELECT MIN(id) FROM core_unidaddemedidadian WHERE LOWER(descripcion) LIKE '%centímetro cúbico%')
),
(
    'GL', 
    'galón', 
    TRUE,
    NOW(),
    NOW(),
    (SELECT MIN(id) FROM core_unidaddemedidadian WHERE LOWER(descripcion) LIKE '%galón%' OR LOWER(descripcion) LIKE '%galon%')
),
(
    'GFA', 
    'garrafón', 
    TRUE,
    NOW(),
    NOW(),
    (SELECT MIN(id) FROM core_unidaddemedidadian WHERE LOWER(descripcion) LIKE '%garrafón%' OR LOWER(descripcion) LIKE '%garrafon%')
),
(
    'GR', 
    'gramo', 
    TRUE,
    NOW(),
    NOW(),
    (SELECT MIN(id) FROM core_unidaddemedidadian WHERE LOWER(descripcion) = 'gramo')
),
(
    'KG', 
    'kilogramo', 
    TRUE,
    NOW(),
    NOW(),
    (SELECT MIN(id) FROM core_unidaddemedidadian WHERE LOWER(descripcion) = 'kilogramo')
),
(
    'L', 
    'litro', 
    TRUE,
    NOW(),
    NOW(),
    (SELECT MIN(id) FROM core_unidaddemedidadian WHERE LOWER(descripcion) = 'litro')
),
(
    'ML', 
    'mililitro', 
    TRUE,
    NOW(),
    NOW(),
    (SELECT MIN(id) FROM core_unidaddemedidadian WHERE LOWER(descripcion) = 'mililitro')
),
(
    'PAQ', 
    'paquete', 
    TRUE,
    NOW(),
    NOW(),
    (SELECT MIN(id) FROM core_unidaddemedidadian WHERE LOWER(descripcion) = 'paquete')
),
(
    'UND', 
    'Unidad', 
    TRUE,
    NOW(),
    NOW(),
    (SELECT MIN(id) FROM core_unidaddemedidadian WHERE LOWER(descripcion) = 'unidad')
)
ON CONFLICT (codigo) DO NOTHING;

-- Mensaje de confirmación
DO $$
BEGIN
    RAISE NOTICE 'Datos de Unidad de Medida cargados exitosamente';
END $$;


