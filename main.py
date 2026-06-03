"""Local dev server — runs on http://localhost:8003"""

from wsgiref.simple_server import make_server
from src.index import app

if __name__ == "__main__":
    with make_server("", 8003, app) as httpd:
        print("Tech Week API dev server at http://localhost:8003")
        httpd.serve_forever()
