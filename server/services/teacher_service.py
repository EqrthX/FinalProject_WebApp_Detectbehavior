"""สร้างและลบบัญชีอาจารย์ (เรียกได้เฉพาะแอดมินผ่าน admin_route)."""

import logging

from fastapi import HTTPException

from config.bn_supabase import supabase_admin
from schemas.teacher import TeacherCreateSchema

logger = logging.getLogger(__name__)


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
        # ไม่ส่งข้อความ error ภายในกลับไปที่ client ให้เก็บไว้ใน log ฝั่ง server แทน
        logger.error("Create teacher failed: %s", e)
        message = str(e).lower()
        if "already" in message or "duplicate" in message:
            raise HTTPException(status_code=409, detail="อีเมลหรือรหัสอาจารย์นี้มีอยู่ในระบบแล้ว")
        raise HTTPException(status_code=400, detail="ไม่สามารถเพิ่มอาจารย์ได้ กรุณาตรวจสอบข้อมูลอีกครั้ง")


async def delete_teacher(user_id: str):
    """ลบข้อมูลอาจารย์และบัญชี Auth ที่ผูกกัน."""
    try:
        supabase_admin.table("teacher").delete().eq("id", user_id).execute()
    except Exception as e:
        # 23503 = foreign key violation: อาจารย์ยังมีตารางสอนอยู่
        if getattr(e, "code", None) == "23503" or "23503" in str(e):
            raise HTTPException(status_code=409, detail="ลบข้อมูลไม่สำเร็จ เนื่องจากอาจารย์ท่านนี้มีตารางสอนอยู่")
        logger.error("Delete teacher failed: %s", e)
        raise HTTPException(status_code=400, detail="ลบข้อมูลไม่สำเร็จ")

    # ลบบัญชี Auth ด้วย ไม่ให้เหลือบัญชีกำพร้าที่ยัง login ได้
    try:
        supabase_admin.auth.admin.delete_user(user_id)
    except Exception as e:
        logger.warning("Teacher row deleted but auth user removal failed: %s", e)

    return {"status": "success", "detail": "ลบข้อมูลเรียบร้อย"}
