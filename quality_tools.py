import psycopg
import json

from getpass import getpass
from datetime import timedelta
from psycopg.rows import dict_row


def connect_db(password):
    return psycopg.connect(
        host="127.0.0.1",
        port=5432,
        dbname="quality_agent",
        user="agent_reader",
        password=password,
        connect_timeout=5,
        row_factory=dict_row,
        options="-c default_transaction_read_only=on"
    )


def query(conn, sql, params=None):
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall()


def get_filters(conn, process="FUR", days=7):

    if not 1 <= days <= 30:
        raise ValueError("Days must be between 1 and 30")

    if process not in ("FUR", "ETCH", "CMP"):
        raise ValueError("Invalid process")

    last_day = query(conn, """
        SELECT MAX(process_time)::date AS last_day
        FROM lot_history
    """)[0]["last_day"]

    end_date = last_day + timedelta(days=1)

    return {
        "process": process,
        "start": end_date - timedelta(days=days),
        "end": end_date
    }


def quality_summary(conn, params):
    return query(conn, """
        SELECT
            l.equipment_id,
            m.measurement_name,
            m.unit,
            COUNT(DISTINCT l.lot_id) AS lot_count,
            ROUND(AVG(m.measurement_value), 2)
                AS avg_value,
            MIN(m.measurement_value) AS min_value,
            MAX(m.measurement_value) AS max_value,
            s.lsl,
            s.usl,
            COUNT(DISTINCT l.lot_id) FILTER (
                WHERE m.measurement_value > s.usl
                   OR m.measurement_value < s.lsl
            ) AS abnormal_count
        FROM lot_history l
        JOIN process_measurement m
            ON l.lot_id = m.lot_id
        JOIN quality_spec s
            ON l.process_id = s.process_id
           AND m.measurement_name = s.measurement_name
        WHERE l.process_id = %(process)s
          AND l.process_time >= %(start)s
          AND l.process_time < %(end)s
        GROUP BY l.equipment_id,
                 m.measurement_name,
                 m.unit, s.lsl, s.usl
        ORDER BY l.equipment_id
    """, params)


def defect_summary(conn, params):
    return query(conn, """
        WITH defects AS (
            SELECT lot_id,
                   SUM(defect_qty) AS defect_qty
            FROM defect_history
            GROUP BY lot_id
        )
        SELECT
            l.equipment_id,
            SUM(l.wafer_qty) AS total_wafers,
            SUM(d.defect_qty) AS defective_wafers,
            ROUND(
                100.0 * SUM(d.defect_qty)
                / NULLIF(SUM(l.wafer_qty), 0), 2
            ) AS defect_rate_pct
        FROM lot_history l
        JOIN defects d
            ON l.lot_id = d.lot_id
        WHERE l.process_id = %(process)s
          AND l.process_time >= %(start)s
          AND l.process_time < %(end)s
        GROUP BY l.equipment_id
        ORDER BY l.equipment_id
    """, params)


def alarm_history(conn, params):
    return query(conn, """
        SELECT
            a.equipment_id,
            a.alarm_code,
            a.alarm_message,
            a.severity,
            a.alarm_time
        FROM equipment_alarm a
        JOIN equipment e
            ON a.equipment_id = e.equipment_id
        WHERE e.process_id = %(process)s
          AND a.alarm_time >= %(start)s
          AND a.alarm_time < %(end)s
        ORDER BY a.alarm_time DESC
    """, params)


def search_rca(conn, params):
    return query(conn, """
        SELECT
            l.lot_id,
            l.equipment_id,
            r.symptom,
            r.root_cause,
            r.corrective_action,
            r.result,
            r.created_at
        FROM rca_history r
        JOIN lot_history l
            ON r.lot_id = l.lot_id
        WHERE l.process_id = %(process)s
          AND r.created_at < %(start)s
        ORDER BY r.created_at DESC
        LIMIT 10
    """, params)


def quality_trend(conn, params):

    return query(conn, """

        SELECT l.process_time::date AS day,

               l.equipment_id, m.measurement_name, m.unit,

               ROUND(AVG(m.measurement_value), 3) AS avg_value,

               MIN(m.measurement_value) AS min_value,

               MAX(m.measurement_value) AS max_value,

               COUNT(DISTINCT l.lot_id) AS lot_count,

               COUNT(DISTINCT l.lot_id) FILTER (

                   WHERE m.measurement_value < s.lsl

                      OR m.measurement_value > s.usl

               ) AS abnormal_count,

               s.target_value, s.lsl, s.usl

        FROM lot_history l

        JOIN process_measurement m ON m.lot_id = l.lot_id

        JOIN quality_spec s ON s.process_id = l.process_id

                           AND s.measurement_name = m.measurement_name

        WHERE l.process_id = %(process)s

          AND l.process_time >= %(start)s

          AND l.process_time < %(end)s

        GROUP BY l.process_time::date, l.equipment_id,

                 m.measurement_name, m.unit,

                 s.target_value, s.lsl, s.usl

        ORDER BY day, l.equipment_id, m.measurement_name

    """, params)





def abnormal_lots(conn, params):

    return query(conn, """

        SELECT l.lot_id, l.equipment_id, l.process_time,

               l.wafer_qty, m.measurement_name,

               m.measurement_value, m.unit, s.lsl, s.usl,

               CASE WHEN m.measurement_value > s.usl

                    THEN 'HIGH' ELSE 'LOW' END AS violation,

               CASE WHEN m.measurement_value > s.usl

                    THEN m.measurement_value - s.usl

                    ELSE s.lsl - m.measurement_value END AS deviation,

               COUNT(*) OVER () AS total_matches

        FROM lot_history l

        JOIN process_measurement m ON m.lot_id = l.lot_id

        JOIN quality_spec s ON s.process_id = l.process_id

                           AND s.measurement_name = m.measurement_name

        WHERE l.process_id = %(process)s

          AND l.process_time >= %(start)s

          AND l.process_time < %(end)s

          AND (m.measurement_value < s.lsl

               OR m.measurement_value > s.usl)

        ORDER BY l.process_time DESC, l.lot_id, m.measurement_name

        LIMIT 100

    """, params)





if __name__ == "__main__":

    password = getpass("Agent Reader Password: ")

    with connect_db(password) as conn:

        print("Database connection successful!")

        params = get_filters(conn, "FUR", 7)

        results = {
            "analysis_period": params,
            "quality_summary": quality_summary(conn, params),
            "defect_summary": defect_summary(conn, params),
            "alarm_history": alarm_history(conn, params),
            "past_rca": search_rca(conn, params)
        }

        print(json.dumps(
            results,
            ensure_ascii=False,
            indent=2,
            default=str
        ))
