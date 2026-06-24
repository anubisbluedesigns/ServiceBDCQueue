from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from .core.config import get_settings
from .core.db import close_connection

settings = get_settings()

app = FastAPI(
    title="Service BDC Queue API",
    version="0.1.0",
    docs_url="/docs" if settings.environment == "development" else None,
    redoc_url=None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_url],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("shutdown")
def shutdown_event():
    close_connection()


@app.get("/health")
def health_check():
    return {"status": "ok", "app": settings.app_name}


# Routers
from .routers import auth, queue

app.include_router(auth.router)
app.include_router(queue.router)

# Coming soon:
# from .routers import lists, dashboard, dnc, recalls, uploads
