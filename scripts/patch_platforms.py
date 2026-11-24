import sqlite3

conn = sqlite3.connect("data/omni_creators_master.db")
cur = conn.cursor()
cur.execute("UPDATE creator_platform_accounts SET platform = 'Bluesky' WHERE account_id LIKE 'bsky_%'")
cur.execute("UPDATE creator_platform_accounts SET platform = 'GitHub' WHERE account_id LIKE 'gh_%'")
conn.commit()
print("Platform accounts updated.")
cur.execute("SELECT platform, COUNT(*) FROM creator_platform_accounts GROUP BY platform")
for row in cur.fetchall():
    print(f"  {row[0]}: {row[1]}")
conn.close()
