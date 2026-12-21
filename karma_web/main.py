"""ASGI entry point:  uvicorn karma_web.main:app --host 127.0.0.1 --port 8000"""
from karma_web.api import create_app

app = create_app()
