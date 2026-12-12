BEGIN;

DO $$
DECLARE
    shift_days integer;
BEGIN
    SELECT CURRENT_DATE - 1 - MAX(process_time)::date
      INTO shift_days
      FROM lot_history;

    IF shift_days IS NULL THEN
        RAISE EXCEPTION 'Demo data is empty';
    END IF;

    UPDATE lot_history
    SET process_time = process_time
                     + shift_days * INTERVAL '1 day';

    UPDATE process_measurement
    SET measured_at = measured_at
                    + shift_days * INTERVAL '1 day';

    UPDATE defect_history
    SET inspected_at = inspected_at
                     + shift_days * INTERVAL '1 day';

    UPDATE equipment_alarm
    SET alarm_time = alarm_time
                   + shift_days * INTERVAL '1 day';

    UPDATE rca_history
    SET created_at = created_at
                   + shift_days * INTERVAL '1 day';

    RAISE NOTICE 'Demo dates shifted by % days', shift_days;
END $$;

COMMIT;
