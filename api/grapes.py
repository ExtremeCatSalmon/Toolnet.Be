import json
import struct
import uuid
from pathlib import Path
from fastapi import APIRouter, UploadFile, File, Form
from fastapi.responses import FileResponse
import sqlite3
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from core.auth import get_current_user
from core.database import get_db
from models.schemas import GrapeCreateRequest, GrapeResponse, GrapesResponse, StandardResponse, TnFileListResponse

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
        result = struct.unpack_from(fmt, view, offset)
        offset += size
        return result

    if len(view) < 8 or bytes(view[:4]) != b"TN\x00\x00":
        raise ValueError("TN 파일 매직이 올바르지 않습니다.")
    offset = 4
    version, = read("<I")
    if version != 1:
        raise ValueError(f"지원하지 않는 TN 버전입니다: {version}")

    source_count = 0
    while True:
        source_length, = read("<I")
        if source_length == 0:
            break
        if source_length > 256 * 1024 or source_count >= 64:
            raise ValueError("모듈 수 또는 원문 크기가 제한을 초과했습니다.")
        if offset + source_length > len(view):
            raise ValueError("모듈 원문 길이가 파일 크기를 초과합니다.")
        offset += source_length
        source_count += 1
    if source_count == 0:
        raise ValueError("TN 파일에는 최소 한 종류의 모듈이 필요합니다.")

    node_count, = read("<I")
    next_node_id, = read("<Q")
    if node_count > 1024:
        raise ValueError("노드 수가 1024개를 초과합니다.")

    ids = set()
    references = []
    max_id = 0
    for _ in range(node_count):
        node_id, kind = read("<QI")
        if node_id == 0 or node_id in ids:
            raise ValueError("노드 ID는 0이 아니며 중복될 수 없습니다.")
        if not 1 <= kind <= source_count:
            raise ValueError("노드 종류 번호가 모듈 목록 범위를 벗어났습니다.")
        ids.add(node_id)
        max_id = max(max_id, node_id)
        read("<8f")
        flow_ends = read("<2i")
        if any(v < -1 or v > 65535 for v in flow_ends):
            raise ValueError("flow_ends 값이 허용 범위를 벗어났습니다.")
        references.extend(v for v in read("<8Q") if v)
        references.extend(v for v in read("<2Q") if v)
        value_length, = read("<H")
        if value_length > 255 or offset + value_length > len(view):
            raise ValueError("노드 값 길이가 올바르지 않습니다.")
        try:
            value = bytes(view[offset:offset + value_length]).decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError("노드 값은 UTF-8이어야 합니다.") from exc
        if "\n" in value or "\r" in value:
            raise ValueError("노드 값은 단일 행이어야 합니다.")
        offset += value_length

    if next_node_id != 0 and next_node_id <= max_id:
        raise ValueError("next_node_id는 저장된 모든 노드 ID보다 커야 합니다.")
    if any(ref not in ids for ref in references):
        raise ValueError("노드 관계가 존재하지 않는 ID를 참조합니다.")
    if offset != len(view):
        raise ValueError("TN 파일 끝에 예상하지 못한 데이터가 있습니다.")
    return "TN v1"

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
    if not file.filename or not file.filename.lower().endswith(".tn"):
        raise HTTPException(status_code=415, detail=".tn 파일만 업로드할 수 있습니다.")
    content = await file.read(32 * 1024 * 1024 + 1)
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
            "INSERT INTO tn_files (title, user, description, file_path) VALUES (?, ?, ?, ?)",
            (title.strip(), current_user, description, stored_name),
        )
        db.commit()
    except Exception:
        stored_path.unlink(missing_ok=True)
        raise
    return {"ok": True, "message": "TN 파일 업로드 완료", "data": {"id": cursor.lastrowid, "file_link": f"/tn/{cursor.lastrowid}/file"}}


@router.get("/tn/{tn_id}/file")
def download_tn_file(tn_id: int, db: sqlite3.Connection = Depends(get_db)):
    row = db.execute("SELECT title, file_path FROM tn_files WHERE id = ?", (tn_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="TN 파일을 찾을 수 없습니다.")
    path = Path(__file__).resolve().parent.parent / "uploads" / row["file_path"]
    if not path.is_file():
        raise HTTPException(status_code=404, detail="저장된 파일을 찾을 수 없습니다.")
    return FileResponse(path, media_type="application/octet-stream", filename=f"{row['title']}.tn")

@router.get("/tn/list", response_model=TnFileListResponse)
def get_tn_file_list(
    page: int = Query(1, ge=1, description="페이지 번호"),
    db: sqlite3.Connection = Depends(get_db),
):
    offset = (page - 1) * PAGE_SIZE
    rows = db.execute(
        """
        SELECT id, title, user, description
        FROM tn_files
        ORDER BY created_at DESC, id DESC
        LIMIT ? OFFSET ?
        """,
        (PAGE_SIZE, offset),
    ).fetchall()
    data = [
        {
            "title": row["title"],
            "user": row["user"],
            "description": row["description"],
            "file_link": f"/tn/{row['id']}/file",
        }
        for row in rows
    ]
    return {"ok": True, "message": "Success", "data": data}

@router.post("/grapes", response_model=StandardResponse)
def create_grape(req: GrapeCreateRequest, db: sqlite3.Connection = Depends(get_db), current_user: str = Depends(get_current_user)):
    for node in req.nodes:
        for s in node.sans:
            if len(s) != 2:
                raise HTTPException(status_code=422, detail="sans 데이터는 반드시 2개의 원소를 가져야 합니다.")

    meta_json = req.meta.model_dump_json()
    nodes_json = json.dumps([node.model_dump() for node in req.nodes])

    cursor = db.execute(
        "INSERT INTO grapes (user, meta, nodes, raw) VALUES (?, ?, ?, ?)",
        (current_user, meta_json, nodes_json, req.raw)
    )
    db.commit()
    return {"ok": True, "message": f"Grape 저장 성공 ({cursor.lastrowid})"}

@router.get("/grapes/{grape_id}", response_model=GrapeResponse)
def get_grape(grape_id: int, db: sqlite3.Connection = Depends(get_db)):
    row = db.execute("SELECT id, meta, nodes, raw FROM grapes WHERE id = ?", (grape_id,)).fetchone()
    if not row:
        return {"ok": False, "message": "Grape not found.", "data": None}
    
    return {
        "ok": True, "message": "Success",
        "data": {
            "id": row["id"],
            "meta": json.loads(row["meta"]),
            "nodes": json.loads(row["nodes"]),
            "raw": row["raw"]
        }
    }

@router.get("/grapes", response_model=GrapesResponse)
def get_grapes_list(
    page: int = Query(..., description="몇번째 패이지 요청인가?"),
    user: Optional[str] = Query(None, description="어떤 유저의 노드에 대한 요청인가?"),
    sort: Optional[int] = Query(None, description="정렬 방식 (0:오래된순, 1:최신순, 2:다운로드 적은순, 3:다운로드 많은순)"),
    db: sqlite3.Connection = Depends(get_db)
):
    offset = (max(1, page) - 1) * PAGE_SIZE
    
    query_parts = ["SELECT id, meta, nodes, raw FROM grapes"]
    conditions, params = [], []
    
    if user:
        conditions.append("user = ?")
        params.append(user)
    if conditions:
        query_parts.append("WHERE " + " AND ".join(conditions))
        
    sort_mapping = {0: "id ASC", 1: "id DESC", 2: "downloads ASC", 3: "downloads DESC"}
    order_by = sort_mapping.get(sort, "id DESC")
        
    query_parts.append(f"ORDER BY {order_by} LIMIT ? OFFSET ?")
    params.extend([PAGE_SIZE, offset])
    
    rows = db.execute(" ".join(query_parts), tuple(params)).fetchall()
    data = [{"id": r["id"], "meta": json.loads(r["meta"]), "nodes": json.loads(r["nodes"]), "raw": r["raw"]} for r in rows]
    return {"ok": True, "message": "Success", "data": data}












