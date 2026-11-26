-- Plan de cuentas base (PUC Colombia).
--
-- La carga completa se realiza con:
--   python manage.py poblar_plan_de_cuentas
--
-- Fuente de datos: contabilidad/sql/PUC.csv (~2.762 cuentas; export plan-de-cuentas.xlsx)
-- Lógica de importación: contabilidad/services/poblar_plan_de_cuentas_loader.py
--
-- Mapeo al modelo ctp_plan_de_cuentas:
--   - Clases 1-9: tipo Mayor (M), sin NIT ni centro de costo.
--   - Grupos (2 díg.) y cuentas (4 díg.): tipo Mayor (M).
--   - Subcuentas (6 díg.) y auxiliares (8+): tipo según CSV (M o D).
--   - TIPOCUENTA del CSV: S → Mayor por nivel; D → Detalle por nivel.
--   - REQUIERENIT / REQUIERECENTRODECOSTO: S → true, N/vacío → false
--     (en cuentas Mayor siempre false).
--   - cuenta_padre_id: deducido por jerarquía del código (ej. 110505 → 1105).
--
-- Este archivo se conserva como referencia; el comando usa PUC.csv, no ejecuta este SQL.

DO $$
BEGIN
    RAISE NOTICE 'Use: python manage.py poblar_plan_de_cuentas';
END $$;
