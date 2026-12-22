from datetime import datetime
from typing import List, Optional, NewType, Tuple
from pydantic import BaseModel, EmailStr

class GrapeMeta(BaseModel):
    name: str
    description: str

NodeId = NewType('NodeId', int)
NodeDataId = NewType('NodeDataId', int)
NodeType = str

class Node(BaseModel):
    id: int
    name: NodeDataId
    sans: List[Tuple[str, str]]
    next: Optional[int] = None

GrapeId = NewType('GrapeId', int)

class Grape(BaseModel):
    id: GrapeId
    meta: GrapeMeta
    nodes: List[Node]
    raw: str

class GrapeCreateRequest(BaseModel):
    meta: GrapeMeta
    nodes: List[Node]
    raw: str

class NodeDataCreateRequest(BaseModel):
    meta: GrapeMeta
    type: NodeType
    inputs: List[str]
    outputs: List[str]
    source: str

class NodeDataResponseModel(BaseModel):
    meta: GrapeMeta
    type: NodeType
    inputs: List[str]
    outputs: List[str]

class NodeDataSourceResponseModel(BaseModel):
    source: str

class StandardResponse(BaseModel):
    ok: bool
    message: str

class GrapeResponse(StandardResponse):
    data: Optional[Grape] = None

class GrapesResponse(StandardResponse):
    data: List[Grape] = []

class TnFileListItem(BaseModel):
    title: str
    user: str
    description: str
    file_link: str

class TnFileListResponse(StandardResponse):
    data: List[TnFileListItem] = []

class NodeDataCreateResponse(StandardResponse):
    data: Optional[NodeDataId] = None

class NodeDataResponse(StandardResponse):
    data: Optional[NodeDataResponseModel] = None

class NodeDataSourceResponse(StandardResponse):
    data: Optional[NodeDataSourceResponseModel] = None

class NodeDataListResponse(StandardResponse):
    data: List[NodeDataResponseModel] = []

class InventoryNodeResponseModel(NodeDataResponseModel):
    id: NodeDataId
    added_at: datetime

class InventoryNodeListResponse(StandardResponse):
    data: List[InventoryNodeResponseModel] = []

class EmailRequest(BaseModel):
    email: EmailStr

class SignupRequest(BaseModel):
    email: EmailStr
    code: str
    name: str

class LoginRequest(BaseModel):
    email: EmailStr
    code: str
