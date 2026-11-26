-- Plazo por defecto para la forma de pago Crédito (método DIAN = 2)
INSERT INTO ttp_forma_pago_plazo (
    forma_de_pago_id,
    plazo,
    porcentaje_valor,
    porcentaje_iva,
    activo,
    created_at,
    updated_at
)
SELECT
    fp.id,
    30,
    100.00,
    100.00,
    TRUE,
    NOW(),
    NOW()
FROM ttp_forma_pago fp
WHERE fp.descripcion = 'Crédito'
  AND fp.metodo_pago_dian = 2
  AND NOT EXISTS (
      SELECT 1
      FROM ttp_forma_pago_plazo fpp
      WHERE fpp.forma_de_pago_id = fp.id
  );
