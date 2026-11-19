import sqlite3
import sys

path = sys.argv[1] if len(sys.argv) > 1 else "local.db"
conn = sqlite3.connect(path)
tables = [r[0] for r in conn.execute("select name from sqlite_master where type='table'").fetchall()]
print("TABLES:", tables)
for t in tables:
    n = conn.execute("select count(*) from %s" % t).fetchone()[0]
    print("  %-24s rows=%d" % (t, n))
print("---- auth_users ----")
for row in conn.execute("select id, email, created_at, last_sign_in_at from auth_users").fetchall():
    print(" ", row)
print("---- sessions ----")
for row in conn.execute("select substr(access_token,1,18), user_id, revoked from sessions").fetchall():
    print(" ", row)
