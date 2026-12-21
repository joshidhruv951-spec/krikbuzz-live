import asyncio
import random
from sqlalchemy.orm import Session
from sqlalchemy import func
from .database import SessionLocal
from .models import Match, Ball
from .ws_manager import ws_manager

BATTERS = ["Rohit", "Virat", "Gill", "Surya", "Hardik", "Pant"]
BOWLERS = ["Starc", "Cummins", "Hazlewood", "Zampa"]

def compute_scoreboard(db: Session, match_id: str, innings: int = 1) -> dict:
    balls = (
        db.query(Ball)
        .filter(Ball.match_id == match_id, Ball.innings == innings)
        .order_by(Ball.seq.asc())
        .all()
    )
    total_runs = sum(b.runs for b in balls)
    wickets = sum(1 for b in balls if b.is_wicket)
    legal_balls = sum(1 for b in balls if b.is_legal)
    overs_done = legal_balls // 6
    balls_rem = legal_balls % 6
    overs_str = f"{overs_done}.{balls_rem}"
    run_rate = round((total_runs / (legal_balls / 6)), 2) if legal_balls > 0 else 0.0
    last_seq = balls[-1].seq if balls else 0

    return {
        "innings": innings,
        "runs": total_runs,
        "wickets": wickets,
        "legal_balls": legal_balls,
        "overs": overs_str,
        "run_rate": run_rate,
        "last_seq": last_seq,
    }

def ball_to_dict(b: Ball) -> dict:
    return {
        "type": "ball",
        "id": b.id,
        "match_id": b.match_id,
        "seq": b.seq,
        "innings": b.innings,
        "over_num": b.over_num,
        "ball_in_over": b.ball_in_over,
        "batter": b.batter,
        "bowler": b.bowler,
        "runs": b.runs,
        "extra_type": b.extra_type,
        "is_legal": b.is_legal,
        "is_wicket": b.is_wicket,
        "commentary": b.commentary,
    }

async def generate_one_ball(match_id: str = "demo") -> dict | None:
    db = SessionLocal()
    try:
        match = db.query(Match).filter(Match.id == match_id).first()
        if not match:
            return None

        last_seq = db.query(func.max(Ball.seq)).filter(Ball.match_id == match_id).scalar() or 0
        innings = match.current_innings

        legal_count = (
            db.query(func.count(Ball.id))
            .filter(Ball.match_id == match_id, Ball.innings == innings, Ball.is_legal == True)
            .scalar()
            or 0
        )
        wickets = (
            db.query(func.count(Ball.id))
            .filter(Ball.match_id == match_id, Ball.innings == innings, Ball.is_wicket == True)
            .scalar()
            or 0
        )

        # Loop forever if innings ends (max_overs reached or 10 wickets)
        if legal_count >= match.max_overs * 6 or wickets >= 10:
            db.query(Ball).filter(Ball.match_id == match_id).delete()
            match.current_innings = 1
            match.innings_summary = None
            db.commit()
            last_seq = 0
            legal_count = 0
            innings = 1

        over_num = legal_count // 6
        next_legal_in_over = (legal_count % 6) + 1

        # Weighted realistic ball outcome
        outcome = random.choices(
            ["0", "1", "2", "3", "4", "6", "W", "wide", "noball"],
            weights=[28, 32, 10, 2, 11, 5, 6, 4, 2],
            k=1,
        )[0]

        runs = 0
        extra_type = "none"
        is_legal = True
        is_wicket = False

        if outcome in ("0", "1", "2", "3", "4", "6"):
            runs = int(outcome)
        elif outcome == "W":
            is_wicket = True
        elif outcome == "wide":
            runs = 1
            extra_type = "wide"
            is_legal = False
        elif outcome == "noball":
            runs = 1
            extra_type = "noball"
            is_legal = False

        ball = Ball(
            match_id=match_id,
            seq=last_seq + 1,
            innings=innings,
            over_num=over_num,
            ball_in_over=next_legal_in_over if is_legal else (legal_count % 6),
            batter=BATTERS[wickets % len(BATTERS)],
            bowler=BOWLERS[over_num % len(BOWLERS)],
            runs=runs,
            extra_type=extra_type,
            is_legal=is_legal,
            is_wicket=is_wicket,
            commentary=f"{'WICKET!' if is_wicket else f'{runs} run(s)'} off {BOWLERS[over_num % len(BOWLERS)]} to {BATTERS[wickets % len(BATTERS)]}",
        )
        db.add(ball)
        db.commit()
        db.refresh(ball)

        payload = ball_to_dict(ball)
        payload["scoreboard"] = compute_scoreboard(db, match_id, innings)

        await ws_manager.broadcast(match_id, payload)
        return payload
    finally:
        db.close()

async def run_demo_simulator(interval_seconds: float = 3.0):
    while True:
        try:
            await generate_one_ball("demo")
        except Exception as e:
            print(f"Simulator error: {e}")
        await asyncio.sleep(interval_seconds)
