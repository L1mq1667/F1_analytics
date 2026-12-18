from datetime import datetime, timezone
from sqlalchemy import (
    Column,
    DateTime,
    Float,
    Integer,
    String,
    UniqueConstraint,
    create_engine,
)
from sqlalchemy.orm import declarative_base, sessionmaker

DATABASE_URL = "sqlite:///./f1_analytics.db"


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False, "timeout": 30},
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


class Race(Base):

    __tablename__ = "races"
    __table_args__ = (UniqueConstraint("season", "round_num"),)

    id = Column(Integer, primary_key=True, index=True)
    season = Column(Integer, index=True, nullable=False)
    round_num = Column(Integer, nullable=False)
    grand_prix = Column(String, nullable=False)
    circuit_name = Column(String, nullable=False)
    country = Column(String, nullable=False)
    locality = Column(String, default="")
    race_date = Column(String, nullable=False)
    race_time = Column(String, default="")
    fp1_date = Column(String, default="")
    quali_date = Column(String, default="")
    lat = Column(Float, nullable=True)
    lon = Column(Float, nullable=True)


class RaceResult(Base):

    __tablename__ = "race_results"
    __table_args__ = (UniqueConstraint("season", "round_num", "driver_code"),)

    id = Column(Integer, primary_key=True, index=True)
    season = Column(Integer, index=True, nullable=False)
    round_num = Column(Integer, index=True, nullable=False)
    driver_code = Column(String, index=True, nullable=False)
    driver_name = Column(String, nullable=False)
    team_name = Column(String, index=True, nullable=False)
    grid_position = Column(Integer, default=0)
    finish_position = Column(Integer, default=0)
    points = Column(Float, default=0.0)
    laps = Column(Integer, default=0)
    status = Column(String, default="")
    race_time = Column(String, default="")


class Driver(Base):

    __tablename__ = "drivers"

    code = Column(String, primary_key=True)
    driver_id = Column(String, default="")
    full_name = Column(String, nullable=False)
    car_number = Column(Integer, nullable=True)
    nationality = Column(String, default="")
    date_of_birth = Column(String, default="")
    current_team = Column(String, default="")
    instagram_url = Column(String, default="")
    photo_url = Column(String, default="")

    career_races = Column(Integer, nullable=True)
    career_wins = Column(Integer, nullable=True)
    career_podiums = Column(Integer, nullable=True)
    career_poles = Column(Integer, nullable=True)
    career_titles = Column(Integer, nullable=True)
    career_updated_at = Column(DateTime, nullable=True)


class Team(Base):

    __tablename__ = "teams"

    name = Column(String, primary_key=True)
    nationality = Column(String, default="")
    base_city = Column(String, default="")
    description = Column(String, default="")
    logo_url = Column(String, default="")


class SyncLog(Base):

    __tablename__ = "sync_log"

    id = Column(Integer, primary_key=True)
    last_sync_at = Column(DateTime, default=utc_now)


class WeatherCache(Base):

    __tablename__ = "weather_cache"
    __table_args__ = (UniqueConstraint("season", "round_num"),)

    id = Column(Integer, primary_key=True, index=True)
    season = Column(Integer, index=True, nullable=False)
    round_num = Column(Integer, nullable=False)
    mode = Column(String, default="")
    condition = Column(String, default="")
    temp_min = Column(Float, nullable=True)
    temp_max = Column(Float, nullable=True)
    wind_max = Column(Float, nullable=True)
    precip_prob = Column(Float, nullable=True)
    precip_sum = Column(Float, nullable=True)
    updated_at = Column(DateTime, default=utc_now)


def init_db() -> None:
    Base.metadata.create_all(bind=engine)