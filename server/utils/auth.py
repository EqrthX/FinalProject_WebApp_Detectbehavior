from typing import Optional

from fastapi import Depends, Header, HTTPException, status, Cookie
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from config.bn_supabase import supabase_admin

bearer = HTTPBearer(auto_error=False)

async def verify_token(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer),
    access_token: Optional[str] = Cookie(None)
):
    token = None
    
    if credentials:
        token = credentials.credentials 
    elif access_token:
        token = access_token

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="ไม่พบสิทธิ์การเข้าใช้งาน บัญชีไม่มีสิทธิ์เข้าถึง",
        )
    try:
        user_response = supabase_admin.auth.get_user(token)
        user = user_response.user
        if not user or not user.id:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="เซสชันหมดอายุ หรือโทเค็นไม่ถูกต้อง",
            )

        return {"id": user.id, "email": user.email}

    except Exception as e:
        print("❌ verify_token error:", e)
        raise HTTPException(status_code=401, detail="เซสชันหมดอายุ หรือโทเค็นไม่ถูกต้อง")

def required_admin(user = Depends(verify_token)):
    query = (
        supabase_admin
        .table("admin")
        .select("id")
        .eq("id", user["id"])
        .execute()
    )

    if not query.data:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
                        detail="เฉพาะผู้ดูแลระบบเท่านั้น",
        )

    return user