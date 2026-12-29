"""One-time database setup: creates the greenhouse DB and runs the schema."""

import psycopg2
from psycopg2.extensions import ISOLATION_LEVEL_AUTOCOMMIT
from pathlib import Path

PG_HOST = "localhost"
PG_PORT = 5432
PG_USER = "postgres"
PG_PASS = "postgres"
DB_NAME = "greenhouse"

INIT_SQL = Path(__file__).parent / "db_init.sql"

# Create database if needed
conn = psycopg2.connect(host=PG_HOST, port=PG_PORT, user=PG_USER, password=PG_PASS)
conn.set_isolation_level(ISOLATION_LEVEL_AUTOCOMMIT)
cur = conn.cursor()
cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (DB_NAME,))
if not cur.fetchone():
    cur.execute(f"CREATE DATABASE {DB_NAME}")
    print(f"Created database: {DB_NAME}")
else:
    print(f"Database already exists: {DB_NAME}")
cur.close()
conn.close()

# Create user/role for the application
conn = psycopg2.connect(host=PG_HOST, port=PG_PORT, user=PG_USER, password=PG_PASS, dbname=DB_NAME)
conn.set_isolation_level(ISOLATION_LEVEL_AUTOCOMMIT)
cur = conn.cursor()
cur.execute("SELECT 1 FROM pg_roles WHERE rolname = 'greenhouse'")
if not cur.fetchone():
    cur.execute("CREATE ROLE greenhouse WITH LOGIN PASSWORD 'greenhouse'")
    cur.execute("GRANT ALL PRIVILEGES ON DATABASE greenhouse TO greenhouse")
    print("Created role: greenhouse")
else:
    print("Role already exists: greenhouse")
cur.close()
conn.close()

# Run schema init
conn = psycopg2.connect(host=PG_HOST, port=PG_PORT, user=PG_USER, password=PG_PASS, dbname=DB_NAME)
conn.autocommit = True
cur = conn.cursor()
sql = INIT_SQL.read_text()
cur.execute(sql)
print("Schema initialized from db_init.sql")

# Grant table permissions to greenhouse role
cur.execute("""
    GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA public TO greenhouse;
    GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public TO greenhouse;
""")
print("Granted table permissions to greenhouse role")

cur.close()
conn.close()
print("\nDatabase setup complete!")
