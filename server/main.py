"""จุดเริ่มต้น FastAPI: สร้างแอป ตั้งค่า middleware และเชื่อม router."""

import os

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from routes import api_router

load_dotenv()

# ระบุโดเมนของ Frontend ที่อนุญาต คั่นด้วยจุลภาค เช่น
# ALLOWED_ORIGINS=http://localhost:5173,https://your-app.vercel.app
DEFAULT_ORIGINS = "http://localhost:5173,http://127.0.0.1:5173"
ALLOWED_ORIGINS = [
    origin.strip().rstrip("/")
    for origin in os.getenv("ALLOWED_ORIGINS", DEFAULT_ORIGINS).split(",")
    if origin.strip()
]

app = FastAPI(
    title="Behavior Detection API",
    version="1.0.0",
    description="Real-time classroom behavior detection system",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

app.include_router(api_router)
