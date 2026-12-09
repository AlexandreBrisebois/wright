def q(cur, name):
    cur.execute(f"SELECT * FROM recipes WHERE name = {name}")
