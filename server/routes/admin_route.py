"""รับคำขอจัดการอาจารย์และตรวจรูปแบบข้อมูลด้วย Pydantic."""

from uuid import UUID

from fastapi import APIRouter, Depends

from schemas.teacher import TeacherCreateSchema
from services import teacher_service
from utils.auth import required_admin
admin_route = APIRouter(prefix="/api/admin", tags=["Admin"])


@admin_route.post("/create-teacher")
async def create_teacher(teacher: TeacherCreateSchema, admin=Depends(required_admin)):
    return await teacher_service.create_teacher(teacher)


@admin_route.delete("/teachers/{user_id}")
async def delete_teacher(user_id: UUID, admin=Depends(required_admin)):
    """Delete the teacher's profile AND login account (admins only)."""
    return await teacher_service.delete_teacher(str(user_id))
