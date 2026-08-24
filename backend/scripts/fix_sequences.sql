-- Đồng bộ lại mọi sequence serial/identity bị tụt sau MAX(id) thực tế.
--
-- Cần khi có row được chèn với id chỉ định tường minh (restore/dump/seed):
-- Postgres KHÔNG tự đẩy sequence trong trường hợp đó, nên INSERT kế tiếp đâm vào
-- id đã tồn tại → duplicate key ... _pkey.
--
-- Idempotent: chỉ setval bảng nào đang lệch, chạy lại nhiều lần vô hại.

DO $$
DECLARE
    r        RECORD;
    seq      TEXT;
    max_id   BIGINT;
    last_val BIGINT;
BEGIN
    FOR r IN
        SELECT c.table_schema, c.table_name, c.column_name
        FROM information_schema.columns c
        JOIN information_schema.tables t
          ON t.table_schema = c.table_schema
         AND t.table_name   = c.table_name
        WHERE c.table_schema = 'public'
          AND t.table_type   = 'BASE TABLE'
          AND pg_get_serial_sequence(
                format('%I.%I', c.table_schema, c.table_name), c.column_name
              ) IS NOT NULL
    LOOP
        seq := pg_get_serial_sequence(
                 format('%I.%I', r.table_schema, r.table_name), r.column_name);

        EXECUTE format('SELECT COALESCE(MAX(%I), 0) FROM %I.%I',
                       r.column_name, r.table_schema, r.table_name)
        INTO max_id;

        SELECT last_value INTO last_val FROM pg_sequences
        WHERE schemaname   = split_part(seq, '.', 1)
          AND sequencename = split_part(seq, '.', 2);

        IF last_val IS NULL OR last_val <= max_id THEN
            PERFORM setval(seq, max_id + 1, false);
            RAISE NOTICE 'FIXED % -> next = %', seq, max_id + 1;
        END IF;
    END LOOP;
END $$;
