"""FastAPI application factory. Endpoints, permissions and source paths are listed in docs/API.md.

Rules enforced here are access checks and input validation only; marking rules are delegated to karma/ via
karma_web.state (command replay) and the core functions compute() and export().
"""
# no "from __future__ import annotations": FastAPI must resolve the Annotated aliases defined in the route modules

import shutil

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from karma_ml.trained import TrainedModels
from karma_web import processing
from karma_web.config import Settings
from karma_web.db import make_engine, make_sessionmaker
from karma_web.errors import install_error_handlers
from karma_web.marking_queue import MarkingQueue
from karma_web.migrate import upgrade
from karma_web.routers import (auth as auth_routes, capture, documents, exams, machine, marking, results, schemes,
                               sheet_tester, system, users)
from karma_web.sheet_marking import Readers
from karma_web.sheet_tester import SheetTester
from karma_web.spa import mount_spa


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    settings.app_dir.mkdir(parents=True, exist_ok=True)
    settings.storage_dir.mkdir(parents=True, exist_ok=True)
    upgrade(settings.db_url)
    engine = make_engine(settings.db_url)
    Sessions = make_sessionmaker(engine)

    jobs = processing.Jobs(Sessions, settings)
    app = FastAPI(title="Rubrica — Intelligent Examination Evaluation System", version="0.1.0", lifespan=jobs.lifespan)
    app.state.settings, app.state.engine, app.state.sessions = settings, engine, Sessions
    app.state.jobs = jobs
    app.state.marking = MarkingQueue(Sessions, settings)     # in memory: empty again after a restart
    install_error_handlers(app)
    app.add_middleware(CORSMiddleware, allow_origins=list(settings.allowed_origins), allow_credentials=False,
                       allow_methods=["*"], allow_headers=["Authorization", "Content-Type"])

    app.include_router(system.router)
    app.include_router(auth_routes.router)
    app.include_router(users.router)
    app.include_router(exams.router)
    app.include_router(schemes.router)
    app.include_router(documents.router)
    app.include_router(capture.router)
    app.include_router(marking.router)
    app.include_router(machine.router)
    app.include_router(results.router)
    tester_dir = settings.app_dir / "sheet_tester"
    shutil.rmtree(tester_dir, ignore_errors=True)            # trial uploads never outlive a restart
    if settings.sheet_tester:                                # off: no routes, nothing in the health report
        app.state.sheet_tester = SheetTester(tester_dir, TrainedModels(settings.trained_dir), Readers(settings))
        app.include_router(sheet_tester.router)
    mount_spa(app)
    return app
