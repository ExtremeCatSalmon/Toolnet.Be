from fastapi import FastAPI
import redis
from core.config import settings
from core.database import init_db
from api.auth import router as auth_router
from api.grapes import router as grapes_router
from api.nodes import router as nodes_router

app = FastAPI(title="Grape API", description="노드 연결 프로그램(Grape) 및 노드 데이터, 인증 관리 API")

@app.on_event("startup")
def on_startup():
    init_db()
    try:
        redis.Redis(host=settings.REDIS_HOST, port=settings.REDIS_PORT, db=settings.REDIS_DB, decode_responses=True).ping()
    except redis.ConnectionError:
        print("Redis 연결 실패")

app.include_router(auth_router)
app.include_router(grapes_router)
app.include_router(nodes_router)
