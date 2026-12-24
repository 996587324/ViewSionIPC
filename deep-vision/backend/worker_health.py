import socket
from core.store import connection

with connection() as db:
    assert db.execute("SELECT 1 FROM workers WHERE id LIKE ? AND julianday('now')-julianday(heartbeat)<30.0/86400 LIMIT 1", (socket.gethostname()+'-%',)).fetchone(), 'worker heartbeat missing'
