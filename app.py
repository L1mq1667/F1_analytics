import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import desc

from models import (
    Driver,
    PracticeResult,
    Race,
    RaceResult,
    SessionLocal,
    SyncLog,
    Team,
    WeatherCache,
    init_db,
)
from sync import get_next_race, sync_everything

BASE_DIR = Path(__file__).resolve().parent


def sync_database_safe(force: bool = False) -> None:
    """Проверяет и обновляет БД в фоне после даты нового этапа."""
    db = SessionLocal()
    try:
        updated = sync_everything(db, force=force)
        if updated:
            print("База данных успешно обновлена.")
        else:
            print("Обновление не требуется — все данные актуальны в БД.")
    except Exception as exc:
        print(f"Ошибка при обновлении данных: {exc}")
    finally:
        db.close()


async def periodic_sync_worker() -> None:
    """Фоновая задача: проверяет обновления раз в сутки."""
    while True:
        await asyncio.sleep(60 * 60 * 24)
        await asyncio.to_thread(sync_database_safe, False)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Инициализирует БД и запускает фоновую проверку без задержки старта."""
    init_db()
    asyncio.create_task(asyncio.to_thread(sync_database_safe, False))
    task = asyncio.create_task(periodic_sync_worker())
    try:
        yield
    finally:
        task.cancel()


app = FastAPI(title="F1 Analytics Service", lifespan=lifespan)

(BASE_DIR / "static").mkdir(exist_ok=True)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")


def get_common_context(db) -> dict:
    """Возвращает общие данные для шапки и подвала всех страниц."""
    seasons_rows = (
        db.query(Race.season).distinct().order_by(desc(Race.season)).all()
    )
    seasons = [row[0] for row in seasons_rows] or [2027, 2026, 2025]
    last_log = db.query(SyncLog).order_by(desc(SyncLog.id)).first()
    last_sync = (
        last_log.last_sync_at.strftime("%d.%m.%Y %H:%M UTC")
        if last_log
        else "нет данных"
    )
    next_race = get_next_race(db)
    return {
        "seasons": seasons,
        "last_sync": last_sync,
        "next_race": next_race,
    }


def is_dnf_status(status: str) -> bool:
    """Определяет, является ли статус финиша сходом (DNF)."""
    if status == "Finished":
        return False
    if "Lap" in str(status):
        return False
    return True


@app.get("/", response_class=HTMLResponse)
@app.get("/schedule", response_class=HTMLResponse)
def schedule_page(request: Request, season: int | None = Query(default=None)):
    """Страница расписания и выбора этапов сезона."""
    db = SessionLocal()
    try:
        common = get_common_context(db)
        selected_season = (
            season if season in common["seasons"] else common["seasons"][0]
        )

        races = (
            db.query(Race)
            .filter_by(season=selected_season)
            .order_by(Race.round_num)
            .all()
        )
        finished_rounds = {
            row[0]
            for row in db.query(RaceResult.round_num)
            .filter_by(season=selected_season)
            .distinct()
            .all()
        }

        return templates.TemplateResponse(
            request=request,
            name="schedule.html",
            context={
                **common,
                "selected_season": selected_season,
                "races": races,
                "finished_rounds": finished_rounds,
            },
        )
    finally:
        db.close()


@app.get("/race/{season}/{round_num}", response_class=HTMLResponse)
def race_detail_page(request: Request, season: int, round_num: int):
    """Страница этапа: погода, практики и результаты гонки из локальной БД."""
    db = SessionLocal()
    try:
        race = (
            db.query(Race)
            .filter_by(season=season, round_num=round_num)
            .first()
        )
        if race is None:
            raise HTTPException(status_code=404, detail="Этап не найден")

        results = (
            db.query(RaceResult)
            .filter_by(season=season, round_num=round_num)
            .order_by(RaceResult.finish_position)
            .all()
        )
        weather = (
            db.query(WeatherCache)
            .filter_by(season=season, round_num=round_num)
            .first()
        )
        practice_rows = (
            db.query(PracticeResult)
            .filter_by(season=season, round_num=round_num)
            .order_by(PracticeResult.session_name, PracticeResult.position)
            .all()
        )
        practices: dict[str, list[PracticeResult]] = {}
        for row in practice_rows:
            practices.setdefault(row.session_name, []).append(row)

        all_races = (
            db.query(Race)
            .filter_by(season=season)
            .order_by(Race.round_num)
            .all()
        )

        return templates.TemplateResponse(
            request=request,
            name="race.html",
            context={
                **get_common_context(db),
                "race": race,
                "results": results,
                "weather": weather,
                "practices": practices,
                "all_races": all_races,
            },
        )
    finally:
        db.close()


@app.get("/standings", response_class=HTMLResponse)
def standings_page(request: Request, season: int | None = Query(default=None)):
    """Страница с отдельными таблицами личного и командного зачёта."""
    db = SessionLocal()
    try:
        common = get_common_context(db)
        selected_season = (
            season if season in common["seasons"] else common["seasons"][0]
        )

        rows = (
            db.query(RaceResult).filter_by(season=selected_season).all()
        )

        drivers_map: dict[str, dict] = {}
        teams_map: dict[str, dict] = {}

        for row in rows:
            drv = drivers_map.setdefault(
                row.driver_code,
                {
                    "code": row.driver_code,
                    "name": row.driver_name,
                    "team": row.team_name,
                    "points": 0.0,
                    "wins": 0,
                    "podiums": 0,
                },
            )
            drv["team"] = row.team_name
            drv["points"] += row.points
            if row.finish_position == 1:
                drv["wins"] += 1
            if 1 <= row.finish_position <= 3:
                drv["podiums"] += 1

            team = teams_map.setdefault(
                row.team_name,
                {
                    "name": row.team_name,
                    "points": 0.0,
                    "wins": 0,
                    "podiums": 0,
                },
            )
            team["points"] += row.points
            if row.finish_position == 1:
                team["wins"] += 1
            if 1 <= row.finish_position <= 3:
                team["podiums"] += 1

        driver_standings = sorted(
            drivers_map.values(),
            key=lambda item: (item["points"], item["wins"]),
            reverse=True,
        )
        team_standings = sorted(
            teams_map.values(),
            key=lambda item: (item["points"], item["wins"]),
            reverse=True,
        )

        return templates.TemplateResponse(
            request=request,
            name="standings.html",
            context={
                **common,
                "selected_season": selected_season,
                "driver_standings": driver_standings,
                "team_standings": team_standings,
            },
        )
    finally:
        db.close()


@app.get("/driver/{code}", response_class=HTMLResponse)
def driver_profile_page(request: Request, code: str):
    """Профиль пилота со статистикой из БД, историей гонок и Instagram."""
    db = SessionLocal()
    try:
        driver = db.query(Driver).filter_by(code=code.upper()).first()
        if driver is None:
            raise HTTPException(status_code=404, detail="Пилот не найден")

        results = (
            db.query(RaceResult)
            .filter_by(driver_code=driver.code)
            .order_by(desc(RaceResult.season), desc(RaceResult.round_num))
            .all()
        )

        races_lookup = {
            (r.season, r.round_num): r.grand_prix
            for r in db.query(Race).all()
        }

        total_points = sum(r.points for r in results)
        wins = sum(1 for r in results if r.finish_position == 1)
        podiums = sum(1 for r in results if 1 <= r.finish_position <= 3)
        dnfs = sum(1 for r in results if is_dnf_status(r.status))
        best_finish = (
            min(r.finish_position for r in results if r.finish_position > 0)
            if results
            else "-"
        )

        stats = {
            "starts": len(results),
            "points": round(total_points, 1),
            "wins": wins,
            "podiums": podiums,
            "dnfs": dnfs,
            "best_finish": best_finish,
        }

        career = None
        if driver.career_races is not None:
            career = {
                "races": driver.career_races,
                "wins": driver.career_wins,
                "podiums": driver.career_podiums,
                "poles": driver.career_poles,
                "titles": driver.career_titles,
            }

        return templates.TemplateResponse(
            request=request,
            name="driver.html",
            context={
                **get_common_context(db),
                "driver": driver,
                "career": career,
                "stats": stats,
                "results": results,
                "races_lookup": races_lookup,
            },
        )
    finally:
        db.close()


@app.get("/team/{team_name}", response_class=HTMLResponse)
def team_profile_page(request: Request, team_name: str):
    """Профиль команды: описание, состав пилотов, надёжность и результаты."""
    db = SessionLocal()
    try:
        team = db.query(Team).filter_by(name=team_name).first()
        if team is None:
            raise HTTPException(status_code=404, detail="Команда не найдена")

        results = (
            db.query(RaceResult)
            .filter_by(team_name=team.name)
            .order_by(desc(RaceResult.season), desc(RaceResult.round_num))
            .all()
        )
        drivers = (
            db.query(Driver)
            .filter_by(current_team=team.name)
            .order_by(Driver.full_name)
            .all()
        )
        races_lookup = {
            (r.season, r.round_num): r.grand_prix
            for r in db.query(Race).all()
        }

        total_points = sum(r.points for r in results)
        wins = sum(1 for r in results if r.finish_position == 1)
        podiums = sum(1 for r in results if 1 <= r.finish_position <= 3)
        dnfs = sum(1 for r in results if is_dnf_status(r.status))
        dnf_rate = round(dnfs / len(results) * 100, 1) if results else 0.0

        stats = {
            "entries": len(results),
            "points": round(total_points, 1),
            "wins": wins,
            "podiums": podiums,
            "dnf_rate": dnf_rate,
        }

        return templates.TemplateResponse(
            request=request,
            name="team.html",
            context={
                **get_common_context(db),
                "team": team,
                "drivers": drivers,
                "stats": stats,
                "results": results[:30],
                "races_lookup": races_lookup,
            },
        )
    finally:
        db.close()


@app.post("/sync")
def manual_sync():
    """Принудительно обновляет базу данных по кнопке из интерфейса."""
    sync_database_safe(force=True)
    return RedirectResponse(url="/schedule", status_code=303)