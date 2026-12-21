from datetime import datetime, timezone
from sqlalchemy import (
    Column, Integer, String, Boolean, DateTime, ForeignKey,
    UniqueConstraint, Text
)
from .database import Base

class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(120), nullable=False)
    email = Column(String(255), unique=True, index=True, nullable=False)
    password_hash = Column(String(255), nullable=False)
    role = Column(String(20), default="fan", nullable=False)  # "fan" or "admin"
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

class Match(Base):
    __tablename__ = "matches"
    id = Column(String(64), primary_key=True, index=True)
    team_a = Column(String(64), nullable=False)
    team_b = Column(String(64), nullable=False)
    status = Column(String(32), default="live")
    current_innings = Column(Integer, default=1)
    max_overs = Column(Integer, default=5)
    innings_summary = Column(Text, nullable=True)

class Ball(Base):
    __tablename__ = "balls"
    id = Column(Integer, primary_key=True, index=True)
    match_id = Column(String(64), ForeignKey("matches.id"), index=True, nullable=False)
    seq = Column(Integer, nullable=False, index=True)
    innings = Column(Integer, nullable=False, default=1)
    over_num = Column(Integer, nullable=False)      # 0-indexed over
    ball_in_over = Column(Integer, nullable=False)  # legal ball 1..6
    batter = Column(String(64), nullable=False)
    bowler = Column(String(64), nullable=False)
    runs = Column(Integer, nullable=False, default=0)
    extra_type = Column(String(20), nullable=False, default="none")  # none, wide, noball
    is_legal = Column(Boolean, nullable=False, default=True)
    is_wicket = Column(Boolean, nullable=False, default=False)
    commentary = Column(Text, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        UniqueConstraint("match_id", "seq", name="uq_match_seq"),
    )

class Prediction(Base):
    __tablename__ = "predictions"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    match_id = Column(String(64), ForeignKey("matches.id"), nullable=False, index=True)
    innings = Column(Integer, nullable=False)
    over_num = Column(Integer, nullable=False)  # 1-indexed over predicted
    bucket = Column(String(16), nullable=False)  # "0-5", "6-10", "11+"
    points = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        UniqueConstraint("user_id", "match_id", "innings", "over_num", name="uq_user_match_over_pred"),
    )

class ChatMessage(Base):
    __tablename__ = "chat_messages"
    id = Column(Integer, primary_key=True, index=True)
    match_id = Column(String(64), ForeignKey("matches.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    user_name = Column(String(120), nullable=False)
    text = Column(String(500), nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
