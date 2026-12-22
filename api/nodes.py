import json
import sqlite3
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from core.auth import get_current_user
from core.database import get_db
from models.schemas import InventoryNodeListResponse, NodeDataCreateRequest, NodeDataCreateResponse, NodeDataListResponse, NodeDataResponse, NodeDataSourceResponse, StandardResponse

PAGE_SIZE = 10

router = APIRouter()

@router.post("/nodes", response_model=NodeDataCreateResponse)
def create_node(req: NodeDataCreateRequest, db: sqlite3.Connection = Depends(get_db), current_user: str = Depends(get_current_user)):
    meta_json = req.meta.model_dump_json()
    inputs_json = json.dumps(req.inputs)
    outputs_json = json.dumps(req.outputs)

    cursor = db.execute(
        "INSERT INTO node_data (user, meta, type, inputs, outputs, source) VALUES (?, ?, ?, ?, ?, ?)",
        (current_user, meta_json, req.type, inputs_json, outputs_json, req.source)
    )
    db.commit()
    return {"ok": True, "message": "Node 생성 완료", "data": cursor.lastrowid}

@router.get("/nodes/{nodeId}/data", response_model=NodeDataResponse)
def get_node_data(nodeId: int, db: sqlite3.Connection = Depends(get_db)):
    row = db.execute("SELECT meta, type, inputs, outputs FROM node_data WHERE id = ?", (nodeId,)).fetchone()
    if not row:
        return {"ok": False, "message": "해당 노드를 찾을 수 없습니다.", "data": None}
    
    return {
        "ok": True, "message": "Success",
        "data": {
            "meta": json.loads(row["meta"]),
            "type": row["type"],
            "inputs": json.loads(row["inputs"]),
            "outputs": json.loads(row["outputs"])
        }
    }

@router.get("/nodes/{nodeId}/source", response_model=NodeDataSourceResponse)
def get_node_source(nodeId: int, db: sqlite3.Connection = Depends(get_db)):
    row = db.execute("SELECT source FROM node_data WHERE id = ?", (nodeId,)).fetchone()
    if not row:
        return {"ok": False, "message": "해당 노드를 찾을 수 없습니다.", "data": None}
    
    return {
        "ok": True, "message": "Success",
        "data": {"source": row["source"]}
    }

@router.get("/nodes", response_model=NodeDataListResponse)
def get_nodes_list(
    page: int = Query(..., description="몇번째 패이지 요청인가?"),
    user: Optional[str] = Query(None, description="어떤 유저의 노드에 대한 요청인가?"),
    sort: Optional[int] = Query(None, description="정렬 방식 (0:오래된순, 1:최신순, 2:다운로드 적은순, 3:다운로드 많은순)"),
    db: sqlite3.Connection = Depends(get_db)
):
    offset = (max(1, page) - 1) * PAGE_SIZE
    
    query_parts = ["SELECT id, meta, type, inputs, outputs FROM node_data"]
    conditions, params = [], []
    
    if user:
        conditions.append("user = ?")
        params.append(user)
    if conditions:
        query_parts.append("WHERE " + " AND ".join(conditions))
        
    sort_mapping = {0: "id ASC", 1: "id DESC"}
    order_by = sort_mapping.get(sort, "id DESC")
        
    query_parts.append(f"ORDER BY {order_by} LIMIT ? OFFSET ?")
    params.extend([PAGE_SIZE, offset])
    
    rows = db.execute(" ".join(query_parts), tuple(params)).fetchall()
    data = [{
        "meta": json.loads(r["meta"]),
        "type": r["type"],
        "inputs": json.loads(r["inputs"]),
        "outputs": json.loads(r["outputs"])
    } for r in rows]
    
    return {"ok": True, "message": "Success", "data": data}

@router.post("/inventory/nodes/{node_id}", response_model=StandardResponse)
def add_node_to_inventory(
    node_id: int,
    db: sqlite3.Connection = Depends(get_db),
    current_user: str = Depends(get_current_user)
):
    node = db.execute("SELECT id FROM node_data WHERE id = ?", (node_id,)).fetchone()
    if not node:
        raise HTTPException(status_code=404, detail="해당 노드를 찾을 수 없습니다.")

    db.execute(
        "INSERT OR IGNORE INTO user_node_inventory (user, node_id) VALUES (?, ?)",
        (current_user, node_id)
    )
    db.commit()
    return {"ok": True, "message": "인벤토리에 노드를 추가했습니다."}

@router.get("/inventory/nodes", response_model=InventoryNodeListResponse)
def get_inventory_nodes(
    page: int = Query(1, ge=1, description="페이지 번호"),
    db: sqlite3.Connection = Depends(get_db),
    current_user: str = Depends(get_current_user)
):
    offset = (page - 1) * PAGE_SIZE
    rows = db.execute(
        """
        SELECT node_data.id, node_data.meta, node_data.type,
               node_data.inputs, node_data.outputs, user_node_inventory.added_at
        FROM user_node_inventory
        JOIN node_data ON node_data.id = user_node_inventory.node_id
        WHERE user_node_inventory.user = ?
        ORDER BY user_node_inventory.added_at DESC, node_data.id DESC
        LIMIT ? OFFSET ?
        """,
        (current_user, PAGE_SIZE, offset)
    ).fetchall()
    data = [{
        "id": row["id"],
        "meta": json.loads(row["meta"]),
        "type": row["type"],
        "inputs": json.loads(row["inputs"]),
        "outputs": json.loads(row["outputs"]),
        "added_at": row["added_at"]
    } for row in rows]
    return {"ok": True, "message": "Success", "data": data}


