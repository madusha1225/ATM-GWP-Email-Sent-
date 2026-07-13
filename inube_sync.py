import pyodbc
import mysql.connector
from datetime import datetime

# -- CONFIG --------------------------------------------------------------------
MSSQL_CONFIG = {
    "server":   "172.18.73.21,58841",
    "database": "ATMProduction",
    "user":     "inube-sa",
    "password": 'fqyA\\S\\97"&H33jy',
    "driver":   "ODBC Driver 17 for SQL Server",
}
MYSQL_CONFIG = {
    "host":     "localhost",
    "database": "bidata",
    "user":     "root",
    "password": "madusha1234",
}
SYNC_FROM_DATE = "2026-01-01"

# -- EXTRACT FROM MS SQL -------------------------------------------------------
def extract_from_inube():
    print("[iNube] Connecting to MS SQL...")
    conn = pyodbc.connect(
        driver="{" + MSSQL_CONFIG['driver'] + "}",
        server=MSSQL_CONFIG['server'],
        database=MSSQL_CONFIG['database'],
        uid=MSSQL_CONFIG['user'],
        pwd=MSSQL_CONFIG['password']
    )
    cursor = conn.cursor()
    print(f"[iNube] Connected. Extracting from {SYNC_FROM_DATE}...")
    cursor.execute("""
        SELECT
            [Policy No],
            [Participant],
            [Business Registration No],
            [Agency],
            [Contact No],
            [Issue Date],
            [Comm Date],
            [Expiry Date],
            [Business Class],
            [Sum Covered],
            [Gross Contribution],
            [CESS],
            [Net Contribution],
            [Management Fee],
            [PolicyID],
            [ChannelDescription],
            [ReportingName],
            [ReportingCode],
            [agencycode],
            [channelCode],
            [participantCode]
        FROM RP.tblDWHProductionReport
        WHERE [Issue Date] >= ?
        ORDER BY [Issue Date]
    """, SYNC_FROM_DATE)
    rows = cursor.fetchall()
    cursor.close()
    conn.close()
    rows = [tuple(row) for row in rows]
    print(f"[iNube] {len(rows)} records extracted.")
    return rows

# -- DEDUPLICATE ROWS ----------------------------------------------------------
def deduplicate_rows(rows):
    seen = set()
    deduped = []
    skipped = 0

    for row in rows:
        policy_no          = str(row[0])[:40]  # Policy No — capped at 40 chars (matches MySQL index)
        issue_date         = str(row[5])        # Issue Date
        gross_contribution = str(row[10])       # Gross Contribution  ? was wrong (was row[12])

        key = (policy_no, issue_date, gross_contribution)

        if key not in seen:
            seen.add(key)
            deduped.append(row)
        else:
            skipped += 1
            print(f"[Dedup] Skipping duplicate: Policy={policy_no}, Date={issue_date}, Gross={gross_contribution}")

    print(f"[Dedup] {skipped} duplicate(s) removed. {len(deduped)} unique records remain.")
    return deduped

# -- LOAD INTO MYSQL -----------------------------------------------------------
def load_to_mysql(rows):
    print("[MySQL] Connecting...")
    conn   = mysql.connector.connect(**MYSQL_CONFIG)
    cursor = conn.cursor()

    # Make sure TRUNCATE actually commits before inserting
    cursor.execute("SET FOREIGN_KEY_CHECKS = 0")
    cursor.execute("TRUNCATE TABLE bidata.tbldwhproductionreport")
    cursor.execute("SET FOREIGN_KEY_CHECKS = 1")
    conn.commit()

    print(f"[MySQL] Table cleared. Inserting {len(rows)} records...")

    cursor.executemany("""
        INSERT IGNORE INTO `bidata`.`tbldwhproductionreport` (
            `Policy No`, `Participant`, `Business Registration No`,
            `Agency`, `Contact No`, `Issue Date`, `Comm Date`,
            `Expiry Date`, `Business Class`, `Sum Covered`,
            `Gross Contribution`, `CESS`, `Net Contribution`,
            `Management Fee`, `PolicyID`, `ChannelDescription`,
            `ReportingName`, `ReportingCode`, `agencycode`,
            `channelCode`, `participantCode`
        ) VALUES (
            %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
            %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
        )
    """, rows)
    conn.commit()

    cursor.execute("SELECT COUNT(*) FROM bidata.tbldwhproductionreport")
    count = cursor.fetchone()[0]
    print(f"[MySQL] Done. Total rows in table: {count}")

    cursor.close()
    conn.close()

# -- MAIN ----------------------------------------------------------------------
if __name__ == "__main__":
    print(f"[Sync] Starting iNube sync at {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    rows = extract_from_inube()
    rows = deduplicate_rows(rows)   # ? correct key now
    load_to_mysql(rows)
    print(f"[Sync] Complete at {datetime.now().strftime('%Y-%m-%d %H:%M')}")