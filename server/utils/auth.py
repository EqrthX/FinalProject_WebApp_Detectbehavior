import logging
from typing import Optional

from fastapi import Depends, HTTPException, status, Cookie
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from config.bn_supabase import supabase_admin

logger = logging.getLogger(__name__)

bearer = HTTPBearer(auto_error=False)


def get_user_from_token(token: Optional[str]) -> Optional[dict]:
    """ตรวจ token กับ Supabase แล้วคืน {"id", "email"} หรือ None ถ้าไม่ผ่าน (เป็น sync: เรียกจาก threadpool)."""
    if not token:
        return None
    try:
        user = supabase_admin.auth.get_user(token).user
    except Exception as exc:
        logger.info("Token verification failed: %s", type(exc).__name__)
        return None
    if not user or not user.id:
        return None
    return {"id": user.id, "email": user.email}


def get_teacher_code(user_id: str) -> Optional[str]:
    """คืนรหัสอาจารย์ (teacher.teacher_id) ของ user นี้ หรือ None ถ้าไม่ใช่อาจารย์."""
    res = supabase_admin.table("teacher").select("teacher_id").eq("id", user_id).execute()
    return res.data[0]["teacher_id"] if res.data else None


def is_admin(user_id: str) -> bool:
    res = supabase_admin.table("admin").select("id").eq("id", user_id).execute()
    return bool(res.data)


# เป็นฟังก์ชัน sync เพื่อให้ FastAPI รันใน threadpool ไม่บล็อก event loop ระหว่างรอ Supabase
def verify_token(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer),
    access_token: Optional[str] = Cookie(None),
):
    token = credentials.credentials if credentials else access_token

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="ไม่พบสิทธิ์การเข้าใช้งาน บัญชีไม่มีสิทธิ์เข้าถึง",
        )

    user = get_user_from_token(token)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="เซสชันหมดอายุ หรือโทเค็นไม่ถูกต้อง",
        )
    return user


def required_admin(user=Depends(verify_token)):
    if not is_admin(user["id"]):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="เฉพาะผู้ดูแลระบบเท่านั้น",
        )
    return user


def camera_actor(user=Depends(verify_token)):
    """ข้อมูลผู้สั่งงานกล้อง: รหัสอาจารย์ที่ผูกกับ token และสถานะแอดมิน."""
    return {
        **user,
        "teacher_code": get_teacher_code(user["id"]),
        "is_admin": is_admin(user["id"]),
    }
