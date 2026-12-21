import asyncio
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends, HTTPException, status, WebSocket, WebSocketDisconnect, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, EmailStr
from sqlalchemy.orm import Session
from sqlalchemy import func

from .config import CORS_ORIGINS
from .database import Base, engine, get_db, SessionLocal
from .models import User, Match, Ball, Prediction, ChatMessage
from .auth import hash_password, verify_password, create_token, get_current_user, require_admin
from .ws_manager import ws_manager
from .simulator import run_demo_simulator, generate_one_ball, compute_scoreboard, ball_to_dict
from .ai_service import moderate_chat_message, answer_match_question

# In-memory sliding window rate limiter: user_id -> deque of timestamps
chat_rate_log: dict[int, deque] = defaultdict(deque)
BUCKET_ORDER = ["0-5", "6-10", "11+"]

def bucket_for_runs(runs: int) -> str:
    if runs <= 5:
        return "0-5"
    if runs <= 10:
        return "6-10"
    return "11+"

def score_predictions_for_completed_overs(db: Session, match_id: str, innings: int):
    preds = (
        db.query(Prediction)
        .filter(Prediction.match_id == match_id, Prediction.innings == innings, Prediction.points == None)
        .all()
    )
    for p in preds:
        over_balls = (
            db.query(Ball)
            .filter(Ball.match_id == match_id, Ball.innings == innings, Ball.over_num == p.over_num - 1)
            .all()
        )
        legal_in_over = sum(1 for b in over_balls if b.is_legal)
        if legal_in_over < 6:
            continue  # Over not completed yet
        over_runs = sum(b.runs for b in over_balls)
        actual = bucket_for_runs(over_runs)
        if p.bucket == actual:
            p.points = 10
        elif abs(BUCKET_ORDER.index(p.bucket) - BUCKET_ORDER.index(actual)) == 1:
            p.points = 3
        else:
            p.points = 0
    db.commit()

def seed_initial_data():
    db = SessionLocal()
    try:
        if not db.query(Match).filter(Match.id == "demo").first():
            db.add(Match(
                id="demo",
                team_a="India",
                team_b="Australia",
                status="live",
                current_innings=1,
                max_overs=5,
            ))
        if not db.query(User).filter(User.email == "admin@krikbuzz.live").first():
            db.add(User(
                name="Match Admin",
                email="admin@krikbuzz.live",
                password_hash=hash_password("Admin@123"),
                role="admin",
            ))
        db.commit()
    finally:
        db.close()

@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    seed_initial_data()
    await ws_manager.init_redis()
    sim_task = asyncio.create_task(run_demo_simulator(3.0))
    yield
    sim_task.cancel()

app = FastAPI(title="Krikbuzz Live API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- Schemas ---
class SignupRequest(BaseModel):
    name: str
    email: EmailStr
    password: str

class LoginRequest(BaseModel):
    email: EmailStr
    password: str

class PredictionRequest(BaseModel):
    innings: int = 1
    over: int
    bucket: str  # "0-5", "6-10", "11+"

class ChatRequest(BaseModel):
    text: str

class AskRequest(BaseModel):
    question: str

def user_public(u: User) -> dict:
    return {"id": u.id, "name": u.name, "email": u.email, "role": u.role}

@app.get("/")
def root():
    return {"message": "Krikbuzz Live API is running", "docs": "/docs", "health": "/api/health"}

@app.get("/api/health")
def health():
    return {"status": "ok"}

# --- Auth (M1) ---
@app.post("/api/auth/signup", status_code=status.HTTP_201_CREATED)
def signup(body: SignupRequest, db: Session = Depends(get_db)):
    if db.query(User).filter(User.email == body.email.lower()).first():
        raise HTTPException(status_code=400, detail="Email already registered")
    user = User(
        name=body.name.strip(),
        email=body.email.lower(),
        password_hash=hash_password(body.password),
        role="fan",
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return {"token": create_token(user), "user": user_public(user)}

@app.post("/api/auth/login")
def login(body: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == body.email.lower()).first()
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    return {"token": create_token(user), "user": user_public(user)}

@app.get("/api/auth/me")
def me(user: User = Depends(get_current_user)):
    return {"user": user_public(user)}

# --- Matches & Balls (M2) ---
@app.get("/api/matches")
def list_matches(db: Session = Depends(get_db)):
    matches = db.query(Match).all()
    result = []
    for m in matches:
        result.append({
            "id": m.id,
            "team_a": m.team_a,
            "team_b": m.team_b,
            "status": m.status,
            "current_innings": m.current_innings,
            "max_overs": m.max_overs,
            "scoreboard": compute_scoreboard(db, m.id, m.current_innings),
        })
    return {"matches": result}

@app.get("/api/matches/{match_id}/balls")
def get_balls(match_id: str, since: int = Query(default=0, ge=0), db: Session = Depends(get_db)):
    balls = (
        db.query(Ball)
        .filter(Ball.match_id == match_id, Ball.seq > since)
        .order_by(Ball.seq.asc())
        .all()
    )
    return {"balls": [ball_to_dict(b) for b in balls]}

@app.post("/api/matches/{match_id}/simulate")
async def trigger_simulate(match_id: str, admin: User = Depends(require_admin)):
    payload = await generate_one_ball(match_id)
    if not payload:
        raise HTTPException(status_code=404, detail="Match not found")
    return {"ball": payload}

# --- Predictions & Leaderboard (M4) ---
@app.post("/api/matches/{match_id}/predictions", status_code=status.HTTP_201_CREATED)
def create_prediction(
    match_id: str,
    body: PredictionRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if body.bucket not in BUCKET_ORDER:
        raise HTTPException(status_code=400, detail="bucket must be '0-5', '6-10', or '11+'")

    # Lock if the requested over has already started
    legal_count = (
        db.query(func.count(Ball.id))
        .filter(Ball.match_id == match_id, Ball.innings == body.innings, Ball.is_legal == True)
        .scalar()
        or 0
    )
    current_over_1idx = (legal_count // 6) + 1
    if body.over < current_over_1idx:
        raise HTTPException(status_code=409, detail="Predictions are locked for this over")

    existing = (
        db.query(Prediction)
        .filter(
            Prediction.user_id == user.id,
            Prediction.match_id == match_id,
            Prediction.innings == body.innings,
            Prediction.over_num == body.over,
        )
        .first()
    )
    if existing:
        raise HTTPException(status_code=409, detail="You already predicted for this over")

    pred = Prediction(
        user_id=user.id,
        match_id=match_id,
        innings=body.innings,
        over_num=body.over,
        bucket=body.bucket,
    )
    db.add(pred)
    db.commit()
    db.refresh(pred)
    return {
        "prediction": {
            "id": pred.id,
            "innings": pred.innings,
            "over": pred.over_num,
            "bucket": pred.bucket,
            "points": pred.points,
        }
    }

@app.get("/api/matches/{match_id}/leaderboard")
def get_leaderboard(match_id: str, db: Session = Depends(get_db)):
    score_predictions_for_completed_overs(db, match_id, 1)
    rows = (
        db.query(
            User.id,
            User.name,
            func.coalesce(func.sum(Prediction.points), 0).label("score"),
            func.count(Prediction.id).label("predictions"),
        )
        .join(Prediction, Prediction.user_id == User.id)
        .filter(Prediction.match_id == match_id)
        .group_by(User.id, User.name)
        .order_by(func.coalesce(func.sum(Prediction.points), 0).desc())
        .all()
    )
    return {
        "leaderboard": [
            {"user_id": r.id, "name": r.name, "score": int(r.score), "predictions": int(r.predictions)}
            for r in rows
        ]
    }

# --- Fan Chat with Rate Limit + AI Moderation (M5) ---
@app.get("/api/matches/{match_id}/chat")
def get_chat(match_id: str, db: Session = Depends(get_db)):
    msgs = (
        db.query(ChatMessage)
        .filter(ChatMessage.match_id == match_id)
        .order_by(ChatMessage.created_at.desc())
        .limit(50)
        .all()
    )
    return {
        "messages": [
            {
                "id": m.id,
                "user_id": m.user_id,
                "user_name": m.user_name,
                "text": m.text,
                "created_at": m.created_at.isoformat(),
            }
            for m in reversed(msgs)
        ]
    }

@app.post("/api/matches/{match_id}/chat", status_code=status.HTTP_201_CREATED)
async def post_chat(
    match_id: str,
    body: ChatRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    text = body.text.strip()
    if not text:
        raise HTTPException(status_code=400, detail="Message cannot be empty")

    # Rate limit: 5 messages per 10 seconds per user
    now = time.time()
    q = chat_rate_log[user.id]
    while q and now - q[0] > 10.0:
        q.popleft()
    if len(q) >= 5:
        raise HTTPException(status_code=429, detail="Rate limit exceeded: max 5 messages per 10 seconds")

    # AI Moderation (returns HTTP 422 on abuse)
    allowed, reason = moderate_chat_message(text)
    if not allowed:
        raise HTTPException(status_code=422, detail=reason)

    q.append(now)
    msg = ChatMessage(match_id=match_id, user_id=user.id, user_name=user.name, text=text)
    db.add(msg)
    db.commit()
    db.refresh(msg)

    payload = {
        "type": "chat",
        "id": msg.id,
        "user_id": msg.user_id,
        "user_name": msg.user_name,
        "text": msg.text,
        "created_at": msg.created_at.isoformat(),
    }
    await ws_manager.broadcast(match_id, payload)
    return {"message": payload}

# --- Ask the Match (M6) ---
@app.post("/api/matches/{match_id}/ask")
def ask_match(match_id: str, body: AskRequest, db: Session = Depends(get_db)):
    answer = answer_match_question(db, match_id, body.question.strip())
    return {"answer": answer}

# --- WebSocket with Reconnect Replay (M3) ---
@app.websocket("/ws")
async def websocket_endpoint(
    websocket: WebSocket,
    matchId: str = Query(default="demo"),
    since: int = Query(default=0, ge=0),
):
    await websocket.accept()
    db = SessionLocal()
    try:
        missed = (
            db.query(Ball)
            .filter(Ball.match_id == matchId, Ball.seq > since)
            .order_by(Ball.seq.asc())
            .all()
        )
        for b in missed:
            await websocket.send_json(ball_to_dict(b))
    finally:
        db.close()

    await ws_manager.connect(matchId, websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(matchId, websocket)
