from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.routes import admin, agents, files, memory, models, tasks, tools


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield


app = FastAPI(title=settings.app_name, lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(models.router)
app.include_router(agents.router)
app.include_router(tasks.router)
app.include_router(admin.router)
app.include_router(tools.router)
app.include_router(files.router)
app.include_router(memory.router)


@app.get("/health")
def health():
    return {"status": "ok"}
