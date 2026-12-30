from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from app.core.config import settings, BASE_DIR
from app.core.database import Base, engine, SessionLocal, migrate_sqlite_schema
from app.core.origin import SAFETY_HEADERS, refusal
from app.models import *  # Ensure all SQLAlchemy models are registered
from app.api.v1.router import api_router
from app.parser.registry import get_registry

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Ensure all tables exist on startup
    Base.metadata.create_all(bind=engine)
    migrate_sqlite_schema(engine)
    # Seed/sync YAML parser templates to SQLite
    db = SessionLocal()
    try:
        registry = get_registry()
        registry.sync_to_db(db)
    finally:
        db.close()
    yield

app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc"
)

# No CORS headers: the dashboard is served from this same origin, and allowing other
# origins would let any website open in the browser read the ledger.

from fastapi.staticfiles import StaticFiles

# Include API v1 router
app.include_router(api_router, prefix=settings.API_V1_STR)

@app.middleware("http")
async def add_no_cache_header(request, call_next):
    response = await call_next(request)
    path = request.url.path
    if path.endswith(".js") or path.endswith(".css") or path == "/" or path.endswith(".html"):
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response

# Keep this the last middleware added: the last one runs first, before any route or file
@app.middleware("http")
async def keep_other_sites_out(request, call_next):
    refused = refusal(request)
    if refused:
        response = JSONResponse({"detail": refused[1]}, status_code=refused[0])
    else:
        response = await call_next(request)
    response.headers.update(SAFETY_HEADERS)
    return response

@app.get("/api/v1/info")
def root_info():
    return {
        "name": settings.PROJECT_NAME,
        "version": settings.VERSION,
        "status": "online",
        "docs": "/docs"
    }

# Serve Web PWA Dashboard static files at root
static_dir = BASE_DIR / "static"
static_dir.mkdir(parents=True, exist_ok=True)
app.mount("/", StaticFiles(directory=str(static_dir), html=True), name="static")

