"""HTTP endpoints สำหรับควบคุมกล้องและบันทึกผลสรุป."""

from typing import Optional

from fastapi import APIRouter, Depends, Query

from services import camera_service, summary_service
from utils.auth import verify_token
from utils.validation import SAFE_NAME_PATTERN

router = APIRouter()


@router.post("/list-camera")
async def list_camera(user=Depends(verify_token)):
    return await camera_service.list_camera(user=user)


@router.post("/start-all")
async def start_all_detections(
    # pattern= makes FastAPI reject values like "../../x" with 422 before our code runs.
    subject_id: Optional[str] = Query(None, pattern=SAFE_NAME_PATTERN),
    group: Optional[str] = Query(None, pattern=SAFE_NAME_PATTERN),
    user=Depends(verify_token),
):
    return await camera_service.start_all_detections(
        subject_id=subject_id, group=group, user=user,
    )


@router.post("/stop-all")
async def stop_all_detections(user=Depends(verify_token)):
    return await camera_service.stop_all_detections(user=user)


@router.post("/close-all")
async def close_all_cameras(user=Depends(verify_token)):
    return await camera_service.close_all_cameras(user=user)


@router.post("/summary-to-supabase")
async def summary_to_supabase_route(user=Depends(verify_token)):
    return await summary_service.summary_to_supabase()
