"""KARMA web layer: persistence (SQLAlchemy), FastAPI endpoints and file storage.

Business rules stay in `karma/`. This package stores each accepted command and rebuilds booklet state by replaying
those commands through the tested core classes (BookletCapture, Workspace, Scheme, totals.compute, export.export).
"""
