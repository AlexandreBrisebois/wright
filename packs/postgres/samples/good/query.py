def q(cur, name):
    cur.execute("SELECT * FROM recipes WHERE name = %s", (name,))
