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
from .routers import auth, queue, dashboard, lists, dnc, recalls, appointments

app.include_router(auth.router)
app.include_router(queue.router)
app.include_router(dashboard.router)
app.include_router(lists.router)
app.include_router(dnc.router)
app.include_router(recalls.router)
app.include_router(appointments.router)
