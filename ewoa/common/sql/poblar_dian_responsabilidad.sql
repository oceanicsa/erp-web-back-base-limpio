-- Script SQL para poblar la tabla ttp_dian_responsabilidad con datos maestros
-- Datos maestros de Responsabilidades DIAN Colombia
-- Ejecutar después de las migraciones

-- Insertar datos de responsabilidades DIAN
INSERT INTO common_dianresponsabilidad (codigo, descripcion, activo, faclatam_id) VALUES
('O-13', 'Gran contribuyente', TRUE, 7),
('O-15', 'Autorretenedor', TRUE, 9),
('O-23', 'Agente de retención IVA', TRUE, 14),
('O-47', 'Régimen simple de tributación', TRUE, 112),
('R-99-PN', 'No aplica – Otros', TRUE, 117)
ON CONFLICT (codigo) DO UPDATE SET 
    descripcion = EXCLUDED.descripcion,
    activo = EXCLUDED.activo,
    faclatam_id = EXCLUDED.faclatam_id;

