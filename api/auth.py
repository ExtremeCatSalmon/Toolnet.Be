import random
import smtplib
from email.mime.text import MIMEText
import sqlite3
from fastapi import APIRouter, BackgroundTasks, Depends, Response
from core.config import settings
from core.auth import create_access_token
from core.database import get_db
from core.redis_client import redis_client
from models.schemas import EmailRequest, SignupRequest, LoginRequest, StandardResponse

router = APIRouter()

def send_verification_email(email_to: str, code: str):
    msg = MIMEText(f"인증 번호는 [{code}] 입니다.\n해당 인증 번호는 3분 동안 유효합니다.")
    msg['Subject'] = 'Grape API 이메일 인증 번호'
    msg['From'] = settings.SMTP_USER
    msg['To'] = email_to
    try:
        with smtplib.SMTP(settings.SMTP_SERVER, settings.SMTP_PORT) as server:
            server.ehlo()
            server.starttls()
            server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            server.send_message(msg)
    except Exception as e:
        print(f"이메일 발송 실패: {e}")

@router.post("/auth/send-code", response_model=StandardResponse)
def send_code(req: EmailRequest, background_tasks: BackgroundTasks):
    verification_code = str(random.randint(100000, 999999))
    redis_client.setex(name=req.email, time=180, value=verification_code)
    background_tasks.add_task(send_verification_email, req.email, verification_code)
    return {"ok": True, "message": "인증 번호 발송 완료"}

@router.post("/auth/signup", response_model=StandardResponse)
def signup(req: SignupRequest, response: Response, db: sqlite3.Connection = Depends(get_db)):
    existing_user = db.execute("SELECT email FROM users WHERE email = ?", (req.email,)).fetchone()
    if existing_user:
        return {"ok": False, "message": "이미 가입된 이메일입니다."}
        
    stored_code = redis_client.get(req.email)
    if not stored_code or stored_code != req.code:
        return {"ok": False, "message": "인증 실패 또는 만료된 코드입니다."}
    redis_client.delete(req.email)
    
    db.execute("INSERT INTO users (email, name) VALUES (?, ?)", (req.email, req.name))
    db.commit()
    
    access_token = create_access_token(data={"sub": req.email, "name": req.name})
    response.set_cookie(key="access_token", value=access_token, httponly=True)
    return {"ok": True, "message": "회원가입 성공"}

@router.post("/auth/login", response_model=StandardResponse)
def login(req: LoginRequest, response: Response, db: sqlite3.Connection = Depends(get_db)):
    user = db.execute("SELECT name FROM users WHERE email = ?", (req.email,)).fetchone()
    if not user:
        return {"ok": False, "message": "가입되지 않은 이메일입니다."}

    stored_code = redis_client.get(req.email)
    if not stored_code or stored_code != req.code:
        return {"ok": False, "message": "인증 실패 또는 만료된 코드입니다."}
    redis_client.delete(req.email)
    
    access_token = create_access_token(data={"sub": req.email, "name": user["name"]})
    response.set_cookie(key="access_token", value=access_token, httponly=True)
    return {"ok": True, "message": "로그인 성공"}

PAGE_SIZE = 10


