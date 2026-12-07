"""FastAPI application entry point."""

from fastapi import FastAPI

from app.api.routes.queries import router as queries_router
from app.api.routes.conversations import router as conversations_router
from app.api.routes.repositories import legacy_router, router as repositories_router

app = FastAPI(title="CodePilot AI")
app.include_router(repositories_router)
app.include_router(queries_router)
app.include_router(conversations_router)
app.include_router(legacy_router)


@app.get("/")
def home() -> dict[str, str]:
    return {"message": "CodePilot AI is running."}


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
