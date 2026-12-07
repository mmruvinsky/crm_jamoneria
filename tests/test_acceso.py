import os
import subprocess
import sys


def test_clave_compartida():
    # se corre en un proceso aparte porque ACCESS_KEY se lee al importar la app
    code = """
import os
os.environ['DATABASE_URL']='sqlite:///./test_acceso.db'
os.environ['ACCESS_KEY']='jamon'
os.environ['COOKIE_SECURE']='0'
from fastapi.testclient import TestClient
from app.main import app
c = TestClient(app)
assert c.get('/api/clientes').status_code == 401
assert c.get('/', follow_redirects=False).headers['location'] == '/acceso'
assert c.post('/acceso', data={'clave': 'mal'}).status_code == 401
r = c.post('/acceso', data={'clave': 'jamon'}, follow_redirects=False)
assert r.status_code == 303
assert c.get('/api/clientes').status_code == 200
"""
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    if os.path.exists("test_acceso.db"):
        os.remove("test_acceso.db")
    assert r.returncode == 0, r.stderr
