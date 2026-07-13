import oracledb
import mysql.connector
from datetime import datetime

# -- CONFIG --------------------------------------------------------------------
ORACLE_CONFIG = {
    "user":     "GTMLIVE",
    "password": "ggTm_jE-c#S#%TR",
    "dsn":      "(DESCRIPTION=(ADDRESS_LIST=(ADDRESS=(PROTOCOL=TCP)(HOST=DBS1-SCAN.TAKAFUL.ODA)(PORT=1521)))(CONNECT_DATA=(SERVICE_NAME=ATMPROD.TAKAFUL.ODA)))"
}

MYSQL_CONFIG = {
    "host":     "localhost",
    "database": "bidata",
    "user":     "root",
    "password": "madusha1234",
}

DEPT_MAP = {
    "11": "Fire",
    "12": "Marine Cargo",
    "13": "Motor",
    "14": "Travel",
    "15": "Engineering",
    "16": "Bond",
    "17": "Health",
    "18": "Liability",
    "19": "Marine Hull",
    "20": "Personal Accident",
    "21": "Workmen Compensation",
    "22": "Life",
}

MANUAL_MONTH = 0
MANUAL_YEAR  = 0

# -- HELPERS -------------------------------------------------------------------
def get_month_year():
    now   = datetime.now()
    month = MANUAL_MONTH if MANUAL_MONTH else now.month
    year  = MANUAL_YEAR  if MANUAL_YEAR  else now.year
    return month, year


# -- EXTRACT FROM ORACLE -------------------------------------------------------
def extract_from_igts(month, year):
    print(f"[IGTS] Connecting to Oracle...")
    conn = oracledb.connect(
        user=ORACLE_CONFIG["user"],
        password=ORACLE_CONFIG["password"],
        dsn=ORACLE_CONFIG["dsn"]
    )
    cursor = conn.cursor()
    print(f"[IGTS] Connected. Extracting for {year}-{month:02d}...")

    # Month GWP
    cursor.execute("""
        SELECT
            h.PPS_PARTY_CODE                                 AS me_code,
            h.PDP_DEPT_CODE                                  AS dept_code,
            h.PBC_BUSICLASS_CODE                             AS busi_class_code,
            SUM(h.GDH_GROSSPREMIUM * h.GDH_FCEXCHANGE_RATE) AS month_gwp,
            EXTRACT(MONTH FROM h.GDH_ISSUEDATE)              AS report_month,
            EXTRACT(YEAR  FROM h.GDH_ISSUEDATE)              AS report_year
        FROM GTMLIVE.GI_GU_DH_DOC_HEADER h
        WHERE h.GDH_POSTING_TAG      = 'Y'
          AND h.GDH_CANCELLATION_TAG IS NULL
          AND h.PDT_DOCTYPE          IN ('P','E')
          AND h.POR_ORG_CODE         = '001001'
          AND h.GDH_RECORD_TYPE      = 'O'
          AND h.PDP_DEPT_CODE        IN ('11','12','13','14','15',
                                         '16','17','18','19','20',
                                         '21','22')
          AND EXTRACT(YEAR  FROM h.GDH_ISSUEDATE) = :yr
          AND EXTRACT(MONTH FROM h.GDH_ISSUEDATE) = :mn
        GROUP BY
            h.PPS_PARTY_CODE,
            h.PDP_DEPT_CODE,
            h.PBC_BUSICLASS_CODE,
            EXTRACT(MONTH FROM h.GDH_ISSUEDATE),
            EXTRACT(YEAR  FROM h.GDH_ISSUEDATE)
    """, yr=year, mn=month)
    month_rows = cursor.fetchall()

    # YTD GWP
    cursor.execute("""
        SELECT
            h.PPS_PARTY_CODE                                 AS me_code,
            h.PDP_DEPT_CODE                                  AS dept_code,
            h.PBC_BUSICLASS_CODE                             AS busi_class_code,
            SUM(h.GDH_GROSSPREMIUM * h.GDH_FCEXCHANGE_RATE) AS ytd_gwp
        FROM GTMLIVE.GI_GU_DH_DOC_HEADER h
        WHERE h.GDH_POSTING_TAG      = 'Y'
          AND h.GDH_CANCELLATION_TAG IS NULL
          AND h.PDT_DOCTYPE          IN ('P','E')
          AND h.POR_ORG_CODE         = '001001'
          AND h.GDH_RECORD_TYPE      = 'O'
          AND h.PDP_DEPT_CODE        IN ('11','12','13','14','15',
                                         '16','17','18','19','20',
                                         '21','22')
          AND EXTRACT(YEAR  FROM h.GDH_ISSUEDATE)  = :yr
          AND EXTRACT(MONTH FROM h.GDH_ISSUEDATE) <= :mn
        GROUP BY
            h.PPS_PARTY_CODE,
            h.PDP_DEPT_CODE,
            h.PBC_BUSICLASS_CODE
    """, yr=year, mn=month)
    ytd_rows = cursor.fetchall()

    cursor.close()
    conn.close()

    # Build month dict key=(me_code, dept_code, busi_class_code)
    month_data = {}
    for r in month_rows:
        if r[3] is not None:
            key = (str(r[0]), str(r[1]), str(r[2]) if r[2] else "")
            month_data[key] = float(r[3])

    # Build ytd dict key=(me_code, dept_code, busi_class_code)
    ytd_data = {}
    for r in ytd_rows:
        if r[3] is not None:
            key = (str(r[0]), str(r[1]), str(r[2]) if r[2] else "")
            ytd_data[key] = float(r[3])

    print(f"[IGTS] {len(month_data)} month rows, {len(ytd_data)} YTD rows.")
    return month_data, ytd_data


# -- LOAD INTO MYSQL -----------------------------------------------------------
def load_to_mysql(month_data, ytd_data, month, year):
    print(f"[MySQL] Connecting...")
    conn   = mysql.connector.connect(**MYSQL_CONFIG)
    cursor = conn.cursor()

    # Ensure table exists
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS `bidata`.`igts_production_staging` (
            id              INT AUTO_INCREMENT PRIMARY KEY,
            me_code         VARCHAR(50),
            dept_code       VARCHAR(10),
            busi_class_code VARCHAR(50),
            class_name      VARCHAR(50),
            month_gwp       DECIMAL(18,2) DEFAULT 0,
            ytd_gwp         DECIMAL(18,2) DEFAULT 0,
            report_month    INT,
            report_year     INT,
            loaded_at       TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                            ON UPDATE CURRENT_TIMESTAMP,
            UNIQUE KEY uq_igts (me_code, dept_code, busi_class_code,
                                report_year, report_month)
        )
    """)
    conn.commit()

    # Fix unique key if old version exists
    try:
        cursor.execute("""
            ALTER TABLE bidata.igts_production_staging DROP INDEX uq_igts
        """)
        conn.commit()
        cursor.execute("""
            ALTER TABLE bidata.igts_production_staging
            ADD UNIQUE KEY uq_igts (me_code, dept_code, busi_class_code,
                                    report_year, report_month)
        """)
        conn.commit()
        print("[MySQL] Unique key updated.")
    except:
        pass

    # Delete current month before reload
    cursor.execute("""
        DELETE FROM bidata.igts_production_staging
        WHERE report_month = %s AND report_year = %s AND id > 0
    """, (month, year))
    deleted = cursor.rowcount
    conn.commit()
    print(f"[MySQL] Cleared {deleted} rows for {year}-{month:02d}")

    # Build rows combining month + ytd
    all_keys = set(month_data.keys()) | set(ytd_data.keys())
    rows = []
    for (me_code, dept_code, busi_class_code) in all_keys:
        month_gwp  = month_data.get((me_code, dept_code, busi_class_code), 0.0)
        ytd_gwp    = ytd_data.get((me_code, dept_code, busi_class_code), 0.0)
        class_name = DEPT_MAP.get(dept_code, "Miscellaneous")
        rows.append((
            me_code,
            dept_code,
            busi_class_code,
            class_name,
            round(month_gwp, 2),
            round(ytd_gwp,   2),
            month,
            year,
        ))

    # Insert in batches of 500
    batch_size = 500
    total = 0
    for i in range(0, len(rows), batch_size):
        batch = rows[i:i + batch_size]
        cursor.executemany("""
            INSERT INTO bidata.igts_production_staging
                (me_code, dept_code, busi_class_code, class_name,
                 month_gwp, ytd_gwp, report_month, report_year)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
                month_gwp  = VALUES(month_gwp),
                ytd_gwp    = VALUES(ytd_gwp),
                class_name = VALUES(class_name),
                loaded_at  = CURRENT_TIMESTAMP
        """, batch)
        conn.commit()
        total += len(batch)
        print(f"[MySQL] Batch {i//batch_size+1}: {total}/{len(rows)} rows")

    cursor.close()
    conn.close()
    print(f"[MySQL] Done. {len(rows)} rows loaded.")


# -- MAIN ----------------------------------------------------------------------
if __name__ == "__main__":
    month, year = get_month_year()
    print(f"[ETL] Running for {year}-{month:02d}")
    month_data, ytd_data = extract_from_igts(month, year)
    load_to_mysql(month_data, ytd_data, month, year)
    print(f"[ETL] Complete.")