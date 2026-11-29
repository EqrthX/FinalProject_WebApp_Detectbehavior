"""รูปแบบข้อมูลสำหรับสร้างอาจารย์ ใช้ field และ validation เดิม."""

from pydantic import BaseModel, Field


class TeacherCreateSchema(BaseModel):
    email: str = Field(min_length=3, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=8, max_length=128)
    teacher_id: str = Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9_-]+$")
    fullname: str = Field(min_length=1, max_length=200)
    major_id: str = Field(min_length=1, max_length=64)  # ตั้งชื่อให้ตรงกับ Frontend และ Database (snake_case)
