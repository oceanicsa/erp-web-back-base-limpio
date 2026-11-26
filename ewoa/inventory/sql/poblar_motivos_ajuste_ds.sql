-- Script SQL para poblar la tabla ttp_dian_motivo_nota_ajuste_ds con datos maestros
-- Solo se ejecuta si la tabla está vacía (0 registros)

DO $$
BEGIN
    -- Verificar si ya existen registros
    IF (SELECT COUNT(*) FROM ttp_dian_motivo_nota_ajuste_ds) > 0 THEN
        RAISE NOTICE 'La tabla ttp_dian_motivo_nota_ajuste_ds ya tiene registros. Saltando población.';
    ELSE
        RAISE NOTICE 'Poblando tabla ttp_dian_motivo_nota_ajuste_ds con 5 registros maestros...';
        
        -- Insertar datos maestros de motivos de ajuste documento soporte
        INSERT INTO ttp_dian_motivo_nota_ajuste_ds (codigo, descripcion, activo, created_at, updated_at) VALUES
        ('1', 'Devolución parcial de los bienes y/o no aceptación parcial del servicio', TRUE, NOW(), NOW()),
        ('2', 'Anulación del documento soporte en adquisiciones efectuadas a sujetos no obligados a expedir factura de venta o documento equivalente', TRUE, NOW(), NOW()),
        ('3', 'Rebaja o descuento parcial o total', TRUE, NOW(), NOW()),
        ('4', 'Ajuste de precio', TRUE, NOW(), NOW()),
        ('5', 'Otros', TRUE, NOW(), NOW())
        ON CONFLICT (codigo) DO NOTHING;
        
        RAISE NOTICE 'Datos de Motivos de Ajuste DS cargados exitosamente (5 registros)';
    END IF;
END $$;

