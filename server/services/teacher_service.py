"""สร้างบัญชีและข้อมูลอาจารย์ด้วยขั้นตอนเดิมของโปรเจกต์."""

import asyncio
import logging

from fastapi import HTTPException, status
from postgrest.exceptions import APIError

from config.bn_supabase import supabase_admin
from schemas.teacher import TeacherCreateSchema

logger = logging.getLogger(__name__)

FOREIGN_KEY_VIOLATION = "23503"  # Postgres: row is still used by another table


def _delete_teacher_blocking(user_id: str) -> None:
    # 1) The profile row first. If the teacher still has schedules, Postgres
    #    refuses (23503) and we stop here with the login account untouched.
    supabase_admin.table("teacher").delete().eq("id", user_id).execute()
    # 2) Then the login account, so the deleted teacher can no longer sign in.
    #    (Deleting only the row, as the browser used to, left the account active.)
    supabase_admin.auth.admin.delete_user(user_id)


async def delete_teacher(user_id: str) -> dict:
    try:
        await asyncio.to_thread(_delete_teacher_blocking, user_id)
    except APIError as exc:
        if exc.code == FOREIGN_KEY_VIOLATION:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="ลบข้อมูลไม่สำเร็จ เนื่องจากอาจารย์ท่านนี้มีตารางสอนอยู่",
            ) from exc
        logger.exception("Delete teacher failed (database)")
        raise HTTPException(status_code=500, detail="ลบข้อมูลไม่สำเร็จ") from exc
    except Exception as exc:
        logger.exception("Delete teacher failed")
        raise HTTPException(status_code=500, detail="ลบข้อมูลไม่สำเร็จ") from exc
    return {"status": "success", "detail": "ลบข้อมูลเรียบร้อย"}


async def create_teacher(teacher: TeacherCreateSchema): # 3. รับค่าผ่าน Schema
    try:
        if not supabase_admin:
            raise Exception("Service Role Key missing on Server")

        # 4. เวลาเรียกใช้ตัวแปร ต้องเรียกผ่าน teacher.xxx
        auth_response = supabase_admin.auth.admin.create_user(
            attributes={
                "email": teacher.email,
                "password": teacher.password,
                "email_confirm": True,
                "user_metadata": { "fullname": teacher.fullname }
            }
        ) 
        new_user = auth_response.user
        
        if not new_user:
            raise Exception("ไม่สามารถสร้าง User Auth ได้")

        # แยกชื่อ-นามสกุล
        name_parts = teacher.fullname.strip().split(" ") 
        first_name = name_parts[0] 
        last_name = " ".join(name_parts[1:]) if len(name_parts) > 1 else ""

        # เตรียมข้อมูลลง DB
        profile_data = {
            "id": new_user.id,
            "teacher_id": teacher.teacher_id,
            "first_name": first_name,
            "last_name": last_name,
            "major_id": teacher.major_id # ตรงนี้ชื่อตรงกันแล้ว ไม่สับสน
        }
        
        result = supabase_admin.table("teacher").insert(profile_data).execute()

        if result.data:
            return {"status": "success", "detail": "เพิ่มอาจารย์เสร็จสิ้น"}
        else:
            return {"status": "success", "detail": "เพิ่มอาจารย์เสร็จสิ้น (No data returned)"}

    except Exception as e:
        print(f"Error Create Teacher: {e}") 
        raise HTTPException(status_code=400, detail=str(e))
