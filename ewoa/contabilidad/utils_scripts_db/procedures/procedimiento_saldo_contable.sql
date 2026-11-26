-- -----------------------------------------------------------------------------
-- Procedimiento y triggers de saldos contables (cte_saldo_contable)
-- Sincroniza saldos al insertar, modificar o eliminar ctm_documento_item.
-- Si cambia año/mes en ctm_documento, reprocesa todos los ítems del documento.
-- -----------------------------------------------------------------------------

CREATE OR REPLACE FUNCTION public.fn_ct_periodo_anterior(
    p_anio INTEGER,
    p_mes INTEGER
)
RETURNS TABLE(
    anio INTEGER,
    mes INTEGER
)
LANGUAGE plpgsql
AS $$
BEGIN
    IF p_mes = 1 THEN
        anio := p_anio - 1;
        mes := 13;
    ELSIF p_mes = 13 THEN
        anio := p_anio;
        mes := 12;
    ELSE
        anio := p_anio;
        mes := p_mes - 1;
    END IF;
    RETURN NEXT;
    RETURN;
END;
$$;


CREATE OR REPLACE FUNCTION public.fn_ct_saldo_delta_neto(
    p_valor NUMERIC,
    p_debito_credito CHAR(1),
    p_factor INTEGER
)
RETURNS NUMERIC
LANGUAGE plpgsql
IMMUTABLE
AS $$
BEGIN
    IF COALESCE(p_valor, 0) = 0 OR p_factor = 0 THEN
        RETURN 0;
    END IF;
    IF p_debito_credito = 'D' THEN
        RETURN p_factor * p_valor;
    ELSIF p_debito_credito = 'C' THEN
        RETURN p_factor * (-1 * p_valor);
    ELSE
        RAISE EXCEPTION 'debito_credito inválido: %', p_debito_credito
            USING ERRCODE = '22023';
    END IF;
END;
$$;


CREATE OR REPLACE FUNCTION public.fn_ct_saldo_final_periodo(
    p_saldo_anterior NUMERIC,
    p_total_debitos NUMERIC,
    p_total_creditos NUMERIC
)
RETURNS NUMERIC
LANGUAGE plpgsql
IMMUTABLE
AS $$
BEGIN
    RETURN COALESCE(p_saldo_anterior, 0)
         + COALESCE(p_total_debitos, 0)
         - COALESCE(p_total_creditos, 0);
END;
$$;


CREATE OR REPLACE FUNCTION public.fn_ct_ensure_saldo_contable_row(
    p_anio INTEGER,
    p_mes INTEGER,
    p_cuenta_contable_id BIGINT,
    p_tercero_id BIGINT,
    p_centro_costo_id BIGINT
)
RETURNS BIGINT
LANGUAGE plpgsql
AS $$
DECLARE
    v_row_id BIGINT;
    v_prev_anio INTEGER;
    v_prev_mes INTEGER;
    v_prev_saldo_anterior NUMERIC(21, 6) := 0;
    v_prev_debitos NUMERIC(21, 6) := 0;
    v_prev_creditos NUMERIC(21, 6) := 0;
BEGIN
    SELECT id
    INTO v_row_id
    FROM cte_saldo_contable
    WHERE anio = p_anio
      AND mes = p_mes
      AND cuenta_contable_id = p_cuenta_contable_id
      AND tercero_id IS NOT DISTINCT FROM p_tercero_id
      AND centro_costo_id IS NOT DISTINCT FROM p_centro_costo_id
    FOR UPDATE;

    IF FOUND THEN
        RETURN v_row_id;
    END IF;

    SELECT pa.anio, pa.mes
    INTO v_prev_anio, v_prev_mes
    FROM fn_ct_periodo_anterior(p_anio, p_mes) pa;

    SELECT
        COALESCE(s.saldo_anterior, 0),
        COALESCE(s.total_debitos, 0),
        COALESCE(s.total_creditos, 0)
    INTO v_prev_saldo_anterior, v_prev_debitos, v_prev_creditos
    FROM cte_saldo_contable s
    WHERE s.anio = v_prev_anio
      AND s.mes = v_prev_mes
      AND s.cuenta_contable_id = p_cuenta_contable_id
      AND s.tercero_id IS NOT DISTINCT FROM p_tercero_id
      AND s.centro_costo_id IS NOT DISTINCT FROM p_centro_costo_id;

    IF FOUND THEN
        v_prev_saldo_anterior := fn_ct_saldo_final_periodo(
            v_prev_saldo_anterior,
            v_prev_debitos,
            v_prev_creditos
        );
    ELSE
        v_prev_saldo_anterior := 0;
    END IF;

    INSERT INTO cte_saldo_contable (
        anio,
        mes,
        cuenta_contable_id,
        tercero_id,
        centro_costo_id,
        saldo_anterior,
        total_debitos,
        total_creditos,
        created_at,
        updated_at
    )
    VALUES (
        p_anio,
        p_mes,
        p_cuenta_contable_id,
        p_tercero_id,
        p_centro_costo_id,
        COALESCE(v_prev_saldo_anterior, 0),
        0,
        0,
        NOW(),
        NOW()
    )
    RETURNING id INTO v_row_id;

    RETURN v_row_id;
END;
$$;


CREATE OR REPLACE FUNCTION public.fn_ct_aplicar_movimiento_saldo(
    p_anio INTEGER,
    p_mes INTEGER,
    p_cuenta_contable_id BIGINT,
    p_tercero_id BIGINT,
    p_centro_costo_id BIGINT,
    p_valor NUMERIC,
    p_debito_credito CHAR(1),
    p_factor INTEGER
)
RETURNS VOID
LANGUAGE plpgsql
AS $$
DECLARE
    v_row_id BIGINT;
    v_delta_neto NUMERIC(21, 6);
BEGIN
    IF COALESCE(p_valor, 0) = 0 OR p_factor = 0 THEN
        RETURN;
    END IF;

    v_delta_neto := fn_ct_saldo_delta_neto(
        p_valor,
        p_debito_credito,
        p_factor
    );

    v_row_id := fn_ct_ensure_saldo_contable_row(
        p_anio,
        p_mes,
        p_cuenta_contable_id,
        p_tercero_id,
        p_centro_costo_id
    );

    IF p_debito_credito = 'D' THEN
        UPDATE cte_saldo_contable
        SET total_debitos = COALESCE(total_debitos, 0) + (p_factor * p_valor),
            updated_at = NOW()
        WHERE id = v_row_id;
    ELSIF p_debito_credito = 'C' THEN
        UPDATE cte_saldo_contable
        SET total_creditos = COALESCE(total_creditos, 0) + (p_factor * p_valor),
            updated_at = NOW()
        WHERE id = v_row_id;
    ELSE
        RAISE EXCEPTION 'debito_credito inválido: %', p_debito_credito
            USING ERRCODE = '22023';
    END IF;

    UPDATE cte_saldo_contable
    SET saldo_anterior = COALESCE(saldo_anterior, 0) + v_delta_neto,
        updated_at = NOW()
    WHERE cuenta_contable_id = p_cuenta_contable_id
      AND tercero_id IS NOT DISTINCT FROM p_tercero_id
      AND centro_costo_id IS NOT DISTINCT FROM p_centro_costo_id
      AND (anio > p_anio OR (anio = p_anio AND mes > p_mes));
END;
$$;


CREATE OR REPLACE FUNCTION public.fn_ct_aplicar_movimiento_desde_item(
    p_item ctm_documento_item,
    p_anio INTEGER,
    p_mes INTEGER,
    p_factor INTEGER
)
RETURNS VOID
LANGUAGE plpgsql
AS $$
BEGIN
    PERFORM fn_ct_aplicar_movimiento_saldo(
        p_anio,
        p_mes,
        p_item.cuenta_contable_id,
        p_item.tercero_id,
        p_item.centro_costo_id,
        p_item.valor_movimiento,
        p_item.debito_credito,
        p_factor
    );
END;
$$;


CREATE OR REPLACE FUNCTION public.trg_ctm_documento_item_saldos()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    v_documento RECORD;
    v_nuevo ctm_documento_item;
    v_viejo ctm_documento_item;
    v_cambio_relevante BOOLEAN;
    is_insert BOOLEAN;
    is_update BOOLEAN;
    is_delete BOOLEAN;
BEGIN
    is_insert := (TG_OP = 'INSERT');
    is_update := (TG_OP = 'UPDATE');
    is_delete := (TG_OP = 'DELETE');

    IF is_insert THEN
        v_nuevo := NEW;
    ELSIF is_update THEN
        v_nuevo := NEW;
        v_viejo := OLD;
    ELSE
        v_viejo := OLD;
    END IF;

    SELECT d.id, d.anio, d.mes, d.anulado
    INTO v_documento
    FROM ctm_documento d
    WHERE d.id = CASE
        WHEN is_delete THEN v_viejo.documento_id
        ELSE v_nuevo.documento_id
    END;

    IF NOT FOUND OR COALESCE(v_documento.anulado, FALSE) THEN
        RETURN CASE WHEN is_delete THEN OLD ELSE NEW END;
    END IF;

    IF is_insert THEN
        PERFORM fn_ct_aplicar_movimiento_desde_item(
            v_nuevo,
            v_documento.anio,
            v_documento.mes,
            1
        );
        RETURN NEW;
    ELSIF is_delete THEN
        PERFORM fn_ct_aplicar_movimiento_desde_item(
            v_viejo,
            v_documento.anio,
            v_documento.mes,
            -1
        );
        RETURN OLD;
    ELSE
        v_cambio_relevante := (
            COALESCE(v_viejo.cuenta_contable_id, 0) <> COALESCE(v_nuevo.cuenta_contable_id, 0)
            OR v_viejo.tercero_id IS DISTINCT FROM v_nuevo.tercero_id
            OR v_viejo.centro_costo_id IS DISTINCT FROM v_nuevo.centro_costo_id
            OR COALESCE(v_viejo.valor_movimiento, 0) <> COALESCE(v_nuevo.valor_movimiento, 0)
            OR COALESCE(v_viejo.debito_credito, '') <> COALESCE(v_nuevo.debito_credito, '')
        );

        IF NOT v_cambio_relevante THEN
            RETURN NEW;
        END IF;

        PERFORM fn_ct_aplicar_movimiento_desde_item(
            v_viejo,
            v_documento.anio,
            v_documento.mes,
            -1
        );
        PERFORM fn_ct_aplicar_movimiento_desde_item(
            v_nuevo,
            v_documento.anio,
            v_documento.mes,
            1
        );
        RETURN NEW;
    END IF;
END;
$$;


CREATE OR REPLACE FUNCTION public.trg_ctm_documento_cambio_periodo_saldos()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    v_item ctm_documento_item;
BEGIN
    IF TG_OP <> 'UPDATE' THEN
        RETURN NEW;
    END IF;

    IF COALESCE(NEW.anulado, FALSE) THEN
        RETURN NEW;
    END IF;

    IF OLD.anio IS NOT DISTINCT FROM NEW.anio
       AND OLD.mes IS NOT DISTINCT FROM NEW.mes THEN
        RETURN NEW;
    END IF;

    FOR v_item IN
        SELECT *
        FROM ctm_documento_item
        WHERE documento_id = NEW.id
    LOOP
        PERFORM fn_ct_aplicar_movimiento_desde_item(v_item, OLD.anio, OLD.mes, -1);
        PERFORM fn_ct_aplicar_movimiento_desde_item(v_item, NEW.anio, NEW.mes, 1);
    END LOOP;

    RETURN NEW;
END;
$$;


DROP TRIGGER IF EXISTS trg_ctm_documento_item_saldos ON ctm_documento_item;

CREATE TRIGGER trg_ctm_documento_item_saldos
AFTER INSERT OR UPDATE OR DELETE
ON ctm_documento_item
FOR EACH ROW
EXECUTE FUNCTION public.trg_ctm_documento_item_saldos();


DROP TRIGGER IF EXISTS trg_ctm_documento_cambio_periodo_saldos ON ctm_documento;

CREATE TRIGGER trg_ctm_documento_cambio_periodo_saldos
AFTER UPDATE OF anio, mes
ON ctm_documento
FOR EACH ROW
EXECUTE FUNCTION public.trg_ctm_documento_cambio_periodo_saldos();
