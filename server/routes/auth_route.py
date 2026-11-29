"""รับข้อมูล login จาก HTTP แล้วส่งต่อให้ service."""

from fastapi import APIRouter, Form, Response

from services import auth_service
from services.auth_service import COOKIE_SECURE

auth_route = APIRouter(prefix="/api/auth", tags=["Auth"])


@auth_route.post("/login-by-id")
async def login_by_teacher_id(
    response: Response,
    teacher_id: str = Form(),
    password: str = Form()
):
    return await auth_service.login_by_teacher_id(
        teacher_id, 
        password, 
        response=response
        )

@auth_route.post("/logout")
async def logout(response: Response):
    response.delete_cookie(key="access_token", httponly=True, samesite="lax", secure=COOKIE_SECURE)
    response.delete_cookie(key="refresh_token", httponly=True, samesite="lax", secure=COOKIE_SECURE)
    
    return {"status": "success", "detail": "ลงชื่อออกจากระบบสำเร็จ"}