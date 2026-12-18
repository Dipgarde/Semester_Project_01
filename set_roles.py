import psycopg2
from config import Config

# email -> department
DEPT_USERS = {
    "fire@test.com": "Fire",
    "police@test.com": "Police",
    "health@test.com": "Health",
    "forest@test.com": "Forest",
    "municipality@test.com": "Municipality",
    "electricity@test.com": "Electricity",
    "disaster@test.com": "Disaster Management",
    "water@test.com": "Municipality",
    "pwd@test.com": "Municipality",
}

conn = psycopg2.connect(Config.DATABASE_URL)
cur = conn.cursor()

for email, dept in DEPT_USERS.items():
    cur.execute("UPDATE users SET role = 'department', department = %s WHERE email = %s", (dept, email))
    print(("OK         " if cur.rowcount else "NOT FOUND  ") + email + "  ->  " + dept)

conn.commit()

print("\nAll users now:")
cur.execute("SELECT email, role, department FROM users ORDER BY role, department")
for row in cur.fetchall():
    print(row)

cur.close()
conn.close()