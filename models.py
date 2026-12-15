from datetime import datetime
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

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


class Race(Base):
    """Этап чемпионата и его расписание."""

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
    """Результат пилота в конкретной гонке."""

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


class PracticeResult(Base):
    """Результаты свободных заездов (FP1, FP2, FP3)."""

    __tablename__ = "practice_results"

    id = Column(Integer, primary_key=True, index=True)
    season = Column(Integer, index=True, nullable=False)
    round_num = Column(Integer, index=True, nullable=False)
    session_name = Column(String, nullable=False)
    position = Column(Integer, nullable=False)
    driver_number = Column(Integer, nullable=False)
    driver_code = Column(String, default="")
    driver_name = Column(String, nullable=False)
    team_name = Column(String, default="")
    best_lap = Column(String, default="")
    laps_count = Column(Integer, default=0)


class Driver(Base):
    """Профиль пилота и его карьерная статистика."""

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
    """Профиль команды."""

    __tablename__ = "teams"

    name = Column(String, primary_key=True)
    nationality = Column(String, default="")
    base_city = Column(String, default="")
    description = Column(String, default="")
    logo_url = Column(String, default="")


class SyncLog(Base):
    """Журнал последнего обновления данных из API."""

    __tablename__ = "sync_log"

    id = Column(Integer, primary_key=True)
    last_sync_at = Column(DateTime, default=datetime.utcnow)


class WeatherCache(Base):
    """Кэш погоды для этапов, чтобы не обращаться к Open-Meteo при открытии."""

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
    updated_at = Column(DateTime, default=datetime.utcnow)


def init_db() -> None:
    """Создаёт все таблицы в базе данных, если их ещё нет."""
    Base.metadata.create_all(bind=engine)