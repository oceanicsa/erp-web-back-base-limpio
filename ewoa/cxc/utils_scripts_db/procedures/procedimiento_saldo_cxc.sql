-- -----------------------------------------------------------------------------
-- Procedimiento de mantenimiento de saldos CxC
-- Sincroniza inm_documento_cxc y cce_saldo_cxc desde eventos de recibos.
-- -----------------------------------------------------------------------------

CREATE OR REPLACE FUNCTION public.fn_cxc_factor_por_clase(p_clase_documento INTEGER)
RETURNS NUMERIC
LANGUAGE plpgsql
AS $$
DECLARE
    c_clase_nc_factura_venta CONSTANT INTEGER := 2;
    c_factor_suma CONSTANT NUMERIC := 1;
    c_factor_resta CONSTANT NUMERIC := -1;
BEGIN
    -- FV(1) y ND(3): el pago disminuye saldo.
    -- NC(2): el pago incrementa saldo.
    IF p_clase_documento = c_clase_nc_factura_venta THEN
        RETURN c_factor_suma;
    END IF;
    RETURN c_factor_resta;
END;
$$;


CREATE OR REPLACE FUNCTION public.fn_cxc_sync_saldo_periodos(
    p_documento_id BIGINT,
    p_fecha_afectacion DATE,
    p_saldo NUMERIC
)
RETURNS VOID
LANGUAGE plpgsql
AS $$
DECLARE
    v_anio SMALLINT;
    v_mes SMALLINT;
BEGIN
    IF p_documento_id IS NULL OR p_fecha_afectacion IS NULL THEN
        RETURN;
    END IF;
    IF COALESCE(p_saldo, 0) < 0 THEN
        RAISE EXCEPTION
            'Saldo negativo no permitido para documento_id=%: %',
            p_documento_id,
            p_saldo
            USING ERRCODE = '22003';
    END IF;

    v_anio := EXTRACT(YEAR FROM p_fecha_afectacion)::SMALLINT;
    v_mes := EXTRACT(MONTH FROM p_fecha_afectacion)::SMALLINT;

    INSERT INTO cce_saldo_cxc (
        activo,
        created_at,
        updated_at,
        anio,
        mes,
        documento_id,
        saldo
    )
    SELECT
        TRUE,
        NOW(),
        NOW(),
        p.anio,
        p.mes,
        p_documento_id,
        COALESCE(p_saldo, 0)
    FROM ttp_periodo p
    WHERE (p.anio > v_anio
       OR (p.anio = v_anio AND p.mes >= v_mes))
      AND p.mes BETWEEN 1 AND 12
    ON CONFLICT (anio, mes, documento_id)
    DO UPDATE SET
        saldo = EXCLUDED.saldo,
        updated_at = NOW();
END;
$$;


CREATE OR REPLACE FUNCTION public.fn_cxc_aplicar_movimiento_documento(
    p_documento_id BIGINT,
    p_valor_pagado NUMERIC,
    p_fecha_afectacion DATE,
    p_es_reversa BOOLEAN
)
RETURNS VOID
LANGUAGE plpgsql
AS $$
DECLARE
    v_saldo_actual NUMERIC(20, 6);
    v_saldo_nuevo NUMERIC(20, 6);
    v_clase_documento INTEGER;
    v_factor NUMERIC;
    v_signo NUMERIC;
    c_signo_reversa CONSTANT NUMERIC := -1;
    c_signo_aplica CONSTANT NUMERIC := 1;
BEGIN
    IF p_documento_id IS NULL OR p_valor_pagado IS NULL THEN
        RETURN;
    END IF;

    SELECT c.saldo, t.clase_documento
    INTO v_saldo_actual, v_clase_documento
    FROM inm_documento_cxc c
    INNER JOIN inm_documento d ON d.id = c.documento_id
    INNER JOIN inp_tipo_documento t ON t.id = d.tipo_de_documento_id
    WHERE c.documento_id = p_documento_id
    FOR UPDATE OF c;

    IF NOT FOUND THEN
        RETURN;
    END IF;

    v_factor := public.fn_cxc_factor_por_clase(v_clase_documento);
    v_signo := CASE
        WHEN COALESCE(p_es_reversa, FALSE) THEN c_signo_reversa
        ELSE c_signo_aplica
    END;
    v_saldo_nuevo := COALESCE(v_saldo_actual, 0) + (COALESCE(p_valor_pagado, 0) * v_factor * v_signo);
    IF v_saldo_nuevo < 0 THEN
        RAISE EXCEPTION
            'Saldo negativo no permitido para documento_id=%: %',
            p_documento_id,
            v_saldo_nuevo
            USING ERRCODE = '22003';
    END IF;

    UPDATE inm_documento_cxc
    SET saldo = v_saldo_nuevo,
        updated_at = NOW()
    WHERE documento_id = p_documento_id;

    PERFORM public.fn_cxc_sync_saldo_periodos(
        p_documento_id,
        p_fecha_afectacion,
        v_saldo_nuevo
    );
END;
$$;


CREATE OR REPLACE FUNCTION public.trg_cxc_documento_cxc_after_insert()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    v_fecha_doc DATE;
BEGIN
    SELECT d.fecha
    INTO v_fecha_doc
    FROM inm_documento d
    WHERE d.id = NEW.documento_id;

    PERFORM public.fn_cxc_sync_saldo_periodos(
        NEW.documento_id,
        v_fecha_doc,
        NEW.saldo
    );
    RETURN NEW;
END;
$$;


CREATE OR REPLACE FUNCTION public.trg_cxc_recibo_factura_pagada_iud()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    v_fecha DATE;
    v_anulado BOOLEAN;
BEGIN
    IF TG_OP = 'INSERT' THEN
        SELECT r.fecha, r.anulado
        INTO v_fecha, v_anulado
        FROM ccm_recibo_caja r
        WHERE r.id = NEW.recibo_caja_id;

        IF FOUND AND COALESCE(v_anulado, FALSE) = FALSE THEN
            PERFORM public.fn_cxc_aplicar_movimiento_documento(
                NEW.documento_id,
                NEW.valor_pagado,
                v_fecha,
                FALSE
            );
        END IF;
        RETURN NEW;
    ELSIF TG_OP = 'UPDATE' THEN
        -- Reversa OLD (si aplica)
        SELECT r.fecha, r.anulado
        INTO v_fecha, v_anulado
        FROM ccm_recibo_caja r
        WHERE r.id = OLD.recibo_caja_id;
        IF FOUND AND COALESCE(v_anulado, FALSE) = FALSE THEN
            PERFORM public.fn_cxc_aplicar_movimiento_documento(
                OLD.documento_id,
                OLD.valor_pagado,
                v_fecha,
                TRUE
            );
        END IF;

        -- Aplica NEW (si aplica)
        SELECT r.fecha, r.anulado
        INTO v_fecha, v_anulado
        FROM ccm_recibo_caja r
        WHERE r.id = NEW.recibo_caja_id;
        IF FOUND AND COALESCE(v_anulado, FALSE) = FALSE THEN
            PERFORM public.fn_cxc_aplicar_movimiento_documento(
                NEW.documento_id,
                NEW.valor_pagado,
                v_fecha,
                FALSE
            );
        END IF;
        RETURN NEW;
    ELSE
        -- DELETE: si no existe recibo padre (cascade), no hace nada aquí.
        SELECT r.fecha, r.anulado
        INTO v_fecha, v_anulado
        FROM ccm_recibo_caja r
        WHERE r.id = OLD.recibo_caja_id;

        IF FOUND AND COALESCE(v_anulado, FALSE) = FALSE THEN
            PERFORM public.fn_cxc_aplicar_movimiento_documento(
                OLD.documento_id,
                OLD.valor_pagado,
                v_fecha,
                TRUE
            );
        END IF;
        RETURN OLD;
    END IF;
END;
$$;


CREATE OR REPLACE FUNCTION public.trg_cxc_recibo_caja_update_anulado()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    v_det RECORD;
BEGIN
    IF TG_OP = 'UPDATE'
       AND COALESCE(OLD.anulado, FALSE) = FALSE
       AND COALESCE(NEW.anulado, FALSE) = TRUE THEN
        FOR v_det IN
            SELECT documento_id, valor_pagado
            FROM ccm_recibo_factura_pagada
            WHERE recibo_caja_id = NEW.id
        LOOP
            PERFORM public.fn_cxc_aplicar_movimiento_documento(
                v_det.documento_id,
                v_det.valor_pagado,
                NEW.fecha,
                TRUE
            );
        END LOOP;
    END IF;
    RETURN NEW;
END;
$$;


CREATE OR REPLACE FUNCTION public.trg_cxc_recibo_caja_before_delete()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    v_det RECORD;
BEGIN
    IF COALESCE(OLD.anulado, FALSE) = FALSE THEN
        FOR v_det IN
            SELECT documento_id, valor_pagado
            FROM ccm_recibo_factura_pagada
            WHERE recibo_caja_id = OLD.id
        LOOP
            PERFORM public.fn_cxc_aplicar_movimiento_documento(
                v_det.documento_id,
                v_det.valor_pagado,
                OLD.fecha,
                TRUE
            );
        END LOOP;
    END IF;
    RETURN OLD;
END;
$$;


CREATE OR REPLACE FUNCTION public.fn_cxc_calcular_saldo_anticipo_hasta_fecha(
    p_tercero_id BIGINT,
    p_fecha_corte DATE
)
RETURNS NUMERIC
LANGUAGE plpgsql
AS $$
DECLARE
    v_saldo NUMERIC;
BEGIN
    IF p_tercero_id IS NULL OR p_fecha_corte IS NULL THEN
        RETURN 0;
    END IF;

    SELECT COALESCE(
        SUM(
            COALESCE(r.valor_excedente, 0) - COALESCE(r.valor_anticipo_aplicado, 0)
        ),
        0
    )
    INTO v_saldo
    FROM ccm_recibo_caja r
    WHERE r.tercero_id = p_tercero_id
      AND COALESCE(r.anulado, FALSE) = FALSE
      AND r.fecha <= p_fecha_corte;

    RETURN GREATEST(v_saldo, 0);
END;
$$;


CREATE OR REPLACE FUNCTION public.fn_cxc_sync_saldo_anticipo_tercero_periodos(
    p_tercero_id BIGINT,
    p_fecha_afectacion DATE
)
RETURNS VOID
LANGUAGE plpgsql
AS $$
DECLARE
    v_anio SMALLINT;
    v_mes SMALLINT;
    v_periodo RECORD;
    v_fecha_corte DATE;
    v_saldo NUMERIC;
BEGIN
    IF p_tercero_id IS NULL OR p_fecha_afectacion IS NULL THEN
        RETURN;
    END IF;

    v_anio := EXTRACT(YEAR FROM p_fecha_afectacion)::SMALLINT;
    v_mes := EXTRACT(MONTH FROM p_fecha_afectacion)::SMALLINT;

    FOR v_periodo IN
        SELECT p.anio, p.mes
        FROM ttp_periodo p
        WHERE (p.anio > v_anio
           OR (p.anio = v_anio AND p.mes >= v_mes))
          AND p.mes BETWEEN 1 AND 12
        ORDER BY p.anio, p.mes
    LOOP
        v_fecha_corte := (
            MAKE_DATE(v_periodo.anio, v_periodo.mes, 1)
            + INTERVAL '1 month - 1 day'
        )::DATE;
        v_saldo := public.fn_cxc_calcular_saldo_anticipo_hasta_fecha(
            p_tercero_id,
            v_fecha_corte
        );

        INSERT INTO cce_saldo_anticipo_tercero (
            activo,
            created_at,
            updated_at,
            anio,
            mes,
            tercero_id,
            saldo
        )
        VALUES (
            TRUE,
            NOW(),
            NOW(),
            v_periodo.anio,
            v_periodo.mes,
            p_tercero_id,
            GREATEST(COALESCE(v_saldo, 0), 0)
        )
        ON CONFLICT (anio, mes, tercero_id)
        DO UPDATE SET
            saldo = EXCLUDED.saldo,
            updated_at = NOW();
    END LOOP;
END;
$$;


CREATE OR REPLACE FUNCTION public.trg_cxc_recibo_caja_sync_saldo_anticipo_iud()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        PERFORM public.fn_cxc_sync_saldo_anticipo_tercero_periodos(
            NEW.tercero_id,
            NEW.fecha
        );
        RETURN NEW;
    ELSIF TG_OP = 'UPDATE' THEN
        IF OLD.fecha IS NOT DISTINCT FROM NEW.fecha
           AND OLD.tercero_id IS NOT DISTINCT FROM NEW.tercero_id
           AND OLD.anulado IS NOT DISTINCT FROM NEW.anulado
           AND OLD.valor_excedente IS NOT DISTINCT FROM NEW.valor_excedente
           AND OLD.valor_anticipo_aplicado IS NOT DISTINCT FROM NEW.valor_anticipo_aplicado THEN
            RETURN NEW;
        END IF;

        PERFORM public.fn_cxc_sync_saldo_anticipo_tercero_periodos(
            OLD.tercero_id,
            OLD.fecha
        );
        PERFORM public.fn_cxc_sync_saldo_anticipo_tercero_periodos(
            NEW.tercero_id,
            NEW.fecha
        );
        RETURN NEW;
    ELSE
        PERFORM public.fn_cxc_sync_saldo_anticipo_tercero_periodos(
            OLD.tercero_id,
            OLD.fecha
        );
        RETURN OLD;
    END IF;
END;
$$;


DROP TRIGGER IF EXISTS trg_cxc_documento_cxc_after_insert ON inm_documento_cxc;
CREATE TRIGGER trg_cxc_documento_cxc_after_insert
AFTER INSERT ON inm_documento_cxc
FOR EACH ROW
EXECUTE FUNCTION public.trg_cxc_documento_cxc_after_insert();

DROP TRIGGER IF EXISTS trg_cxc_recibo_factura_pagada_iud ON ccm_recibo_factura_pagada;
CREATE TRIGGER trg_cxc_recibo_factura_pagada_iud
AFTER INSERT OR UPDATE OR DELETE ON ccm_recibo_factura_pagada
FOR EACH ROW
EXECUTE FUNCTION public.trg_cxc_recibo_factura_pagada_iud();

DROP TRIGGER IF EXISTS trg_cxc_recibo_caja_update_anulado ON ccm_recibo_caja;
CREATE TRIGGER trg_cxc_recibo_caja_update_anulado
AFTER UPDATE OF anulado ON ccm_recibo_caja
FOR EACH ROW
EXECUTE FUNCTION public.trg_cxc_recibo_caja_update_anulado();

DROP TRIGGER IF EXISTS trg_cxc_recibo_caja_before_delete ON ccm_recibo_caja;
CREATE TRIGGER trg_cxc_recibo_caja_before_delete
BEFORE DELETE ON ccm_recibo_caja
FOR EACH ROW
EXECUTE FUNCTION public.trg_cxc_recibo_caja_before_delete();

DROP TRIGGER IF EXISTS trg_cxc_recibo_caja_sync_saldo_anticipo_iud ON ccm_recibo_caja;
CREATE TRIGGER trg_cxc_recibo_caja_sync_saldo_anticipo_iud
AFTER INSERT OR DELETE OR UPDATE OF fecha, tercero_id, anulado, valor_excedente, valor_anticipo_aplicado ON ccm_recibo_caja
FOR EACH ROW
EXECUTE FUNCTION public.trg_cxc_recibo_caja_sync_saldo_anticipo_iud();
