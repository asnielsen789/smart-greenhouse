import psycopg2

conn = psycopg2.connect(host="localhost", dbname="greenhouse", user="greenhouse", password="greenhouse")
cur = conn.cursor()
cur.execute("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' ORDER BY table_name")
print("Tables:")
for row in cur.fetchall():
    print(f"  {row[0]}")
cur.close()
conn.close()
