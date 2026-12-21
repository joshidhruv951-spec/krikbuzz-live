import re
from collections import defaultdict
from sqlalchemy.orm import Session
from .config import GEMINI_API_KEY
from .models import Ball

# Simple safety fallback list if GEMINI_API_KEY is not set yet
BAD_WORDS = {"idiot", "stupid", "abuse", "fuck", "shit", "bitch", "mc", "bc", "chutiya"}

def _get_client():
    if not GEMINI_API_KEY:
        return None
    try:
        from google import genai
        return genai.Client(api_key=GEMINI_API_KEY)
    except Exception:
        return None

def moderate_chat_message(text: str) -> tuple[bool, str]:
    """Returns (is_allowed, reason). Blocks abusive messages."""
    lowered = text.lower()
    words = set(re.findall(r"[a-z0-9]+", lowered))
    if words & BAD_WORDS:
        return False, "Message blocked by moderation policy (abusive language)."

    client = _get_client()
    if not client:
        return True, "ok"

    try:
        prompt = (
            "You are a cricket match chat moderator. "
            "Reply ONLY with 'ALLOW' or 'BLOCK'. "
            "Block hate speech, slurs, harassment, or explicit abuse. Allow normal cricket banter.\n"
            f"Message: {text}"
        )
        res = client.models.generate_content(model="gemini-2.0-flash", contents=prompt)
        verdict = (res.text or "").strip().upper()
        if "BLOCK" in verdict:
            return False, "Message blocked by AI moderation."
        return True, "ok"
    except Exception:
        # Fail-open with basic word filter already checked above
        return True, "ok"

def build_match_stats(db: Session, match_id: str) -> dict:
    balls = db.query(Ball).filter(Ball.match_id == match_id).order_by(Ball.seq.asc()).all()
    if not balls:
        return {"total_balls": 0, "runs": 0, "wickets": 0, "overs": "0.0", "run_rate": 0.0}

    batter_runs = defaultdict(int)
    batter_balls = defaultdict(int)
    bowler_wickets = defaultdict(int)
    bowler_runs = defaultdict(int)

    for b in balls:
        if b.extra_type == "none":
            batter_runs[b.batter] += b.runs
        if b.is_legal:
            batter_balls[b.batter] += 1
        bowler_runs[b.bowler] += b.runs
        if b.is_wicket:
            bowler_wickets[b.bowler] += 1

    total_runs = sum(b.runs for b in balls)
    wickets = sum(1 for b in balls if b.is_wicket)
    legal_balls = sum(1 for b in balls if b.is_legal)
    overs_str = f"{legal_balls // 6}.{legal_balls % 6}"
    rr = round(total_runs / (legal_balls / 6), 2) if legal_balls else 0.0

    top_scorer = max(batter_runs.items(), key=lambda x: x[1], default=(None, 0))
    top_bowler = max(bowler_wickets.items(), key=lambda x: x[1], default=(None, 0))

    return {
        "total_balls": len(balls),
        "runs": total_runs,
        "wickets": wickets,
        "overs": overs_str,
        "run_rate": rr,
        "batter_runs": dict(batter_runs),
        "batter_balls": dict(batter_balls),
        "bowler_wickets": dict(bowler_wickets),
        "bowler_runs": dict(bowler_runs),
        "top_scorer": {"name": top_scorer[0], "runs": top_scorer[1]} if top_scorer[0] else None,
        "top_bowler": {"name": top_bowler[0], "wickets": top_bowler[1]} if top_bowler[0] else None,
    }

def answer_match_question(db: Session, match_id: str, question: str) -> str:
    stats = build_match_stats(db, match_id)
    if stats["total_balls"] == 0:
        return "No balls have been bowled yet in this match, so I cannot answer that."

    client = _get_client()
    if client:
        try:
            prompt = (
                "You are a factual cricket match assistant. "
                "Answer the user's question using ONLY the JSON match data below. "
                "NEVER invent, guess, or assume any number not in the data. "
                "If the data cannot answer the question, clearly say you don't have that information.\n\n"
                f"Match Data: {stats}\n\n"
                f"Question: {question}\n"
                "Answer concisely in 1-2 sentences:"
            )
            res = client.models.generate_content(model="gemini-2.0-flash", contents=prompt)
            if res.text:
                return res.text.strip()
        except Exception:
            pass

    # Grounded deterministic fallback (never invents stats!)
    q = question.lower()
    if "top scorer" in q or "highest" in q or "most runs" in q:
        ts = stats.get("top_scorer")
        return f"The top scorer is {ts['name']} with {ts['runs']} runs." if ts else "No scoring data yet."
    if "wicket" in q or "top bowler" in q or "best bowler" in q:
        tb = stats.get("top_bowler")
        return f"The leading wicket-taker is {tb['name']} with {tb['wickets']} wicket(s)." if tb else "No wickets taken yet."
    if "score" in q or "run rate" in q or "over" in q:
        return f"Current score is {stats['runs']}/{stats['wickets']} in {stats['overs']} overs (Run rate: {stats['run_rate']})."
    return "I can only answer questions supported by the live match data (score, run rate, overs, top scorer, or top bowler)."

def generate_ball_commentary(ball_data: dict) -> str:
    client = _get_client()
    if client:
        try:
            prompt = (
                "Write ONE short, energetic cricket commentary line (max 15 words) "
                "using ONLY this ball data. Do not invent fielders or shot details not implied.\n"
                f"Ball: {ball_data}"
            )
            res = client.models.generate_content(model="gemini-2.0-flash", contents=prompt)
            if res.text:
                return res.text.strip()
        except Exception:
            pass

    if ball_data.get("is_wicket"):
        return f"BIG WICKET! {ball_data['bowler']} sends {ball_data['batter']} walking back!"
    if ball_data.get("runs") == 6:
        return f"MASSIVE SIX! {ball_data['batter']} launches {ball_data['bowler']} over the ropes!"
    if ball_data.get("runs") == 4:
        return f"CRACKING FOUR! {ball_data['batter']} finds the boundary off {ball_data['bowler']}."
    if ball_data.get("extra_type") != "none":
        return f"Extra delivery ({ball_data['extra_type']}) by {ball_data['bowler']}."
    return f"{ball_data['runs']} run(s) taken by {ball_data['batter']} off {ball_data['bowler']}."
