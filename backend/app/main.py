import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.auth_dependencies import authorize_request
from app.routers import auth

from app.routers import goals, rep_types, reps, summary, debrief, history, tasks, push
from app.scheduler import init_scheduler, scheduler

# Nothing configured logging, so app loggers emitted nothing under uvicorn's
# default handlers — converting the scheduler's print() calls to logging would
# otherwise have made the resolved job fire times invisible, which is the one
# signal that catches a timezone regression.
logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s [%(name)s] %(message)s",
)

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Replaces the deprecated on_event("startup"/"shutdown") hooks. The scheduler
    is started here and stopped on the way out; APScheduler's AsyncIOScheduler
    needs a running event loop, which this context has.
    """
    init_scheduler()
    yield
    if scheduler.running:
        scheduler.shutdown()


app = FastAPI(
    title="Daily Tracker",
    version="0.1.0",
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)


def private_headers(response):
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@app.middleware("http")
async def prevent_shared_caching(request: Request, call_next):
    try:
        response = await call_next(request)
    except Exception as exc:
        # Avoid logging exception bodies that could carry request or provider data.
        logger.error("Unhandled tracker request failure (%s)", type(exc).__name__)
        response = JSONResponse({"detail": "Internal server error"}, status_code=500)
    return private_headers(response)


@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, exc: RequestValidationError):
    return JSONResponse({"detail": "Invalid request"}, status_code=422)


app.include_router(auth.router)
for tracker in (goals, rep_types, reps, summary, debrief, history, tasks, push):
    app.include_router(tracker.router, dependencies=[Depends(authorize_request)])


@app.get("/healthz", response_model=dict[str, str])
async def healthz() -> dict[str, str]:
    return {"status": "ok"}
