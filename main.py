import schedule
import time
import subprocess

def job():
    print("Running scripts...")
    subprocess.run(["python", "send_daily_report.py"])

# Run every day at 08:00 AM
schedule.every().day.at("08:00").do(job)

print("Scheduler started...")

while True:
    schedule.run_pending()
    time.sleep(60)