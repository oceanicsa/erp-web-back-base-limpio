-- Script SQL para poblar la tabla common_diantipodeimpuesto con datos maestros
-- Datos maestros de Tipos de Impuesto DIAN Colombia
-- Ejecutar después de las migraciones

-- Insertar datos de tipos de impuesto DIAN
INSERT INTO common_diantipodeimpuesto (codigo, nombre, descripcion, faclatam_id) VALUES
('01', 'IVA', 'Impuesto sobre la Ventas', 1),
('02', 'IC', 'Impuesto al Consumo Departamental', 2),
('03', 'ICA', 'Impuesto de Industria, Comercio y Aviso', 3),
('04', 'INC', 'Impuesto Nacional al Consumo', 4),
('05', 'ReteIVA', 'Retención sobre el IVA', 5),
('06', 'ReteRenta', 'Retención sobre Renta', 6),
('07', 'ReteICA', 'Retención sobre el ICA', 7),
('20', 'FtoHorticultura', 'Cuota de Fomento Hortifrutícula', 8),
('21', 'Timbre', 'Impuesto de Timbre', 9),
('22', 'INC Bolsas', 'Impuesto Nacional al Consumo de Bolsa Plástica', 10),
('23', 'INCarbono', 'Impuesto Nacional del Carbono', 11),
('24', 'INCombustibles', 'Impuesto Nacional a los Combustibles', 12),
('25', 'Sobretasa Combustibles', 'Sobretasa a los combustibles', 13),
('26', 'Sordicom', 'Contribución minoristas (Combustibles)', 14),
('ZZ', 'No aplica', 'Otros tributos, tasas, contribuciones, y similares', 15),
('30', 'IC Porcentual', 'Impuesto al Consumo de Datos', 16),
('08', 'IC Datos', 'Impuesto al Consumo Departamental Porcentual', 17),
('ZA', 'IVA e INC', 'IVA e INC', 18),
('32', 'ICL', 'Impuesto al Consumo de Licores', 19),
('33', 'INPP', 'Impuesto nacional productos plásticos', 20),
('34', 'IBUA', 'Impuesto a las bebidas ultraprocesadas azucaradas', 21),
('35', 'ICUI', 'Impuesto a los productos comestibles ultraprocesados industrialmente y/o con alto contenido de azúcares añadidos, sodio o grasas saturadas', 22),
('36', 'ADV', 'AD VALOREM', 23)
ON CONFLICT (codigo) DO UPDATE SET 
    nombre = EXCLUDED.nombre,
    descripcion = EXCLUDED.descripcion,
    faclatam_id = EXCLUDED.faclatam_id;

