"""Intentionally vulnerable test fixture. Never use this pattern in production."""

def lookup_user(connection, request):
    user_id = request.args.get("id")
    query = f"SELECT * FROM users WHERE id = {user_id}"
    return connection.execute(query).fetchone()
