import json
import struct
import math
import uuid
from pathlib import Path
from fastapi import APIRouter, UploadFile, File, Form, Depends, HTTPException, Query
from fastapi.responses import FileResponse
import sqlite3
from core.auth import get_current_user
from core.database import get_db
from models.schemas import TnFileListResponse

PAGE_SIZE = 10
router = APIRouter()

def validate_tn_file(data: bytes) -> str:
    if len(data) > 32 * 1024 * 1024:
        raise ValueError("TN 파일은 32 MiB 이하여야 합니다.")
    view = memoryview(data)
    offset = 0

    def read(fmt: str):
        nonlocal offset
        size = struct.calcsize(fmt)
        if offset + size > len(view):
            raise ValueError("파일이 중간에 끝났습니다.")
        values = struct.unpack_from(fmt, view, offset)
        offset += size
        return values

    def read_bytes(length: int) -> bytes:
        nonlocal offset
        if offset + length > len(view):
            raise ValueError("파일이 중간에 끝났습니다.")
        result = bytes(view[offset:offset + length])
        offset += length
        return result

    def finite(values, label: str):
        if any(not math.isfinite(value) for value in values):
            raise ValueError(f"{label}에 유한하지 않은 숫자가 있습니다.")
        return values

    if len(view) < 8 or bytes(view[:4]) != b"TN\x00\x00":
        raise ValueError("TN 파일 매직이 올바르지 않습니다.")
    offset = 4
    version, = read("<I")
    if version not in (1, 2, 3, 4):
        raise ValueError(f"지원하지 않는 TN 버전입니다: {version}")

    sources = []
    while True:
        source_length, = read("<I")
        if source_length == 0:
            break
        if source_length > 256 * 1024 or len(sources) >= 64:
            raise ValueError("모듈 수 또는 원문 크기가 제한을 초과했습니다.")
        sources.append(read_bytes(source_length))
    if not sources:
        raise ValueError("TN 파일에는 최소 한 종류의 모듈이 필요합니다.")

    node_count, = read("<I")
    next_node_id, = read("<Q")
    if node_count > 1024:
        raise ValueError("노드 수가 1024개를 초과합니다.")

    ids, references = set(), []
    max_id = 0
    node_values = []
    for _ in range(node_count):
        node_id, kind = read("<QI")
        if node_id == 0 or node_id in ids:
            raise ValueError("노드 ID는 0이 아니며 중복될 수 없습니다.")
        if not 1 <= kind <= len(sources):
            raise ValueError("노드 종류 번호가 모듈 목록 범위를 벗어났습니다.")
        ids.add(node_id)
        max_id = max(max_id, node_id)
        finite(read("<8f"), "노드 기하 정보")
        flow_ends = read("<2i")
        if any(value < -1 or value > 65535 for value in flow_ends):
            raise ValueError("flow_ends 값이 허용 범위를 벗어났습니다.")
        args = read("<8Q")
        nexts = read("<2Q")
        references.extend(value for value in (*args, *nexts) if value)
        value_length, = read("<H")
        if value_length > 255:
            raise ValueError("노드 값은 255바이트 이하여야 합니다.")
        try:
            value = read_bytes(value_length).decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError("노드 값은 UTF-8이어야 합니다.") from exc
        if "\n" in value or "\r" in value or "\x00" in value:
            raise ValueError("노드 값은 NUL과 개행이 없는 단일 행이어야 합니다.")
        node_values.append((args, value))

    if next_node_id != 0 and next_node_id <= max_id:
        raise ValueError("next_node_id는 저장된 모든 노드 ID보다 커야 합니다.")
    if any(reference not in ids for reference in references):
        raise ValueError("노드 관계가 존재하지 않는 ID를 참조합니다.")

    # v2+ stores 8 input names and 2 flow names for every source.
    if version >= 2:
        for _ in sources:
            for _slot in range(10):
                name_length, = read("<B")
                if name_length > 127:
                    raise ValueError("포트 이름은 127바이트 이하여야 합니다.")
                try:
                    name = read_bytes(name_length).decode("utf-8")
                except UnicodeDecodeError as exc:
                    raise ValueError("포트 이름은 UTF-8이어야 합니다.") from exc
                if "\n" in name or "\r" in name or "\x00" in name:
                    raise ValueError("포트 이름은 NUL과 개행이 없는 단일 행이어야 합니다.")


    angles = [0.0] * node_count
    lengths = [[0.0] * 8 for _ in range(node_count)]
    if version >= 3:
        angles = [finite(read("<f"), "child_angle")[0] for _ in range(node_count)]
        if any(value < -360.0 or value > 360.0 for value in angles):
            raise ValueError("child_angle은 -360~360 범위여야 합니다.")
    if version >= 4:
        for index, (args, _value) in enumerate(node_values):
            values = finite(read("<8f"), "child_lengths")
            if any(value < 0.0 or value > 196608.0 for value in values):
                raise ValueError("child_lengths는 0~196608 범위여야 합니다.")
            if any(length != 0.0 and child == 0 for child, length in zip(args, values)):
                raise ValueError("빈 args 슬롯의 child_length는 0이어야 합니다.")
            lengths[index] = values

    if offset != len(view):
        raise ValueError("TN 파일 끝에 정의되지 않은 데이터가 있습니다.")
    return f"TN v{version}"
@router.post("/tn/upload")
async def upload_tn_file(
    title: str = Form(...),
    file: UploadFile = File(...),
    description: str = Form(...),
    db: sqlite3.Connection = Depends(get_db),
    current_user: str = Depends(get_current_user),
):
    if not title.strip():
        raise HTTPException(status_code=422, detail="제목은 비워둘 수 없습니다.")
    if not file.filename or Path(file.filename).suffix.lower() not in {".tn", ".lua"}:
        raise HTTPException(status_code=415, detail=".tn 또는 .lua 파일만 업로드할 수 있습니다.")
    content = await file.read(32 * 1024 * 1024 + 1)
    if Path(file.filename).suffix.lower() == ".tn":
        try:
            validate_tn_file(content)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    upload_dir = Path(__file__).resolve().parent.parent / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    stored_name = f"{uuid.uuid4().hex}.tn"
    stored_path = upload_dir / stored_name
    try:
        stored_path.write_bytes(content)
        cursor = db.execute(
            "INSERT INTO tn_files (title, user, description, file_path, file_name) VALUES (?, ?, ?, ?, ?)",
            (title.strip(), current_user, description, stored_name, Path(file.filename).name),
        )
        db.commit()
    except Exception:
        stored_path.unlink(missing_ok=True)
        raise
    return {"ok": True, "message": "TN 파일 업로드 완료", "data": {"id": cursor.lastrowid, "file_link": f"/tn/{cursor.lastrowid}/file"}}


@router.get("/tn/{tn_id}/file")
def download_tn_file(tn_id: int, db: sqlite3.Connection = Depends(get_db)):
    row = db.execute("SELECT title, file_path, file_name FROM tn_files WHERE id = ?", (tn_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="TN 파일을 찾을 수 없습니다.")
    path = Path(__file__).resolve().parent.parent / "uploads" / row["file_path"]
    if not path.is_file():
        raise HTTPException(status_code=404, detail="저장된 파일을 찾을 수 없습니다.")
    return FileResponse(path, media_type="application/octet-stream", filename=row["file_name"] or f"{row['title']}.tn")





@router.get("/tn/list", response_model=TnFileListResponse)
def get_tn_file_list(page: int = Query(1, ge=1, description="페이지 번호"), db: sqlite3.Connection = Depends(get_db)):
    offset = (page - 1) * PAGE_SIZE
    rows = db.execute(
        "SELECT id, title, user, description, file_name FROM tn_files ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
        (PAGE_SIZE, offset),
    ).fetchall()
    data = [{
        "title": row["title"],
        "file_name": row["file_name"] or row["title"],
        "user": row["user"],
        "description": row["description"],
        "file_link": f"/tn/{row['id']}/file",
    } for row in rows]
    return {"ok": True, "message": "Success", "data": data}











