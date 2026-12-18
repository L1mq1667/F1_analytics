from datetime import date
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import desc

from models import (
    Driver,
    Race,
    RaceResult,
    SessionLocal,
    SyncLog,
    Team,
    WeatherCache,
    init_db,
)

BASE_DIR = Path(__file__).resolve().parent

TEAM_COLORS = {
    "Red Bull": "#3671C6",
    "Mercedes": "#27F4D2",
    "Ferrari": "#E8002D",
    "McLaren": "#FF8000",
    "Aston Martin": "#229971",
    "Alpine F1 Team": "#FF87BC",
    "Williams": "#64C4FF",
    "RB F1 Team": "#6692FF",
    "Haas F1 Team": "#B6BABD",
    "Sauber": "#52E252",
    "Audi": "#E10600",
    "Cadillac F1 Team": "#D4AF37",
}

init_db()
app = FastAPI(title="F1 Analytics Service")

(BASE_DIR / "static").mkdir(exist_ok=True)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")


def get_next_race(db) -> Race | None:
    today_str = date.today().isoformat()
    return (
        db.query(Race)
        .filter(Race.race_date >= today_str)
        .order_by(Race.race_date)
        .first()
    )


def get_common_context(db) -> dict:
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
    return {
        "seasons": seasons,
        "last_sync": last_sync,
        "next_race": get_next_race(db),
    }


def is_dnf_status(status: str) -> bool:
    if status == "Finished":
        return False
    if "Lap" in str(status):
        return False
    return True


def build_position_chart(results: list[RaceResult]) -> dict | None:
    if not results:
        return None

    grid_sorted = sorted(
        results,
        key=lambda r: (r.grid_position == 0, r.grid_position, r.finish_position),
    )
    finish_sorted = sorted(
        results,
        key=lambda r: (r.finish_position == 0, r.finish_position),
    )

    row_h = 30
    header_h = 34
    pad_bottom = 16
    grid_y_map: dict[str, tuple[int, int]] = {}
    finish_y_map: dict[str, tuple[int, int]] = {}

    left_rows = []
    for idx, r in enumerate(grid_sorted, start=1):
        y = header_h + (idx - 1) * row_h + row_h // 2
        grid_y_map[r.driver_code] = (idx, y)
        left_rows.append(
            {
                "pos_label": "PL" if r.grid_position == 0 else str(r.grid_position),
                "code": r.driver_code,
                "name": r.driver_name,
                "color": TEAM_COLORS.get(r.team_name, "#888899"),
                "y": y,
            }
        )

    right_rows = []
    for idx, r in enumerate(finish_sorted, start=1):
        y = header_h + (idx - 1) * row_h + row_h // 2
        finish_y_map[r.driver_code] = (idx, y)
        grid_idx, _ = grid_y_map[r.driver_code]
        delta = grid_idx - idx
        right_rows.append(
            {
                "pos_label": str(r.finish_position or idx),
                "code": r.driver_code,
                "name": r.driver_name,
                "color": TEAM_COLORS.get(r.team_name, "#888899"),
                "y": y,
                "delta": delta,
                "dnf": is_dnf_status(r.status),
            }
        )

    paths = []
    for r in finish_sorted:
        code = r.driver_code
        grid_idx, y1 = grid_y_map[code]
        fin_idx, y2 = finish_y_map[code]
        delta = grid_idx - fin_idx

        if delta > 0:
            kind, stroke, z_order = "gain", "#22c55e", 2
        elif delta < 0:
            kind, stroke, z_order = "loss", "#ef4444", 1
        else:
            kind, stroke, z_order = "hold", "#525260", 0

        paths.append(
            {
                "code": code,
                "name": r.driver_name,
                "kind": kind,
                "stroke": stroke,
                "z_order": z_order,
                "delta": delta,
                "d": f"M 136 {y1} C 280 {y1}, 400 {y2}, 544 {y2}",
            }
        )

    paths.sort(key=lambda item: item["z_order"])

    return {
        "height": header_h + len(results) * row_h + pad_bottom,
        "left_rows": left_rows,
        "right_rows": right_rows,
        "paths": paths,
    }


@app.get("/", response_class=HTMLResponse)
def home_page(
    request: Request,
    season: int | None = Query(default=None),
    round_num: int | None = Query(default=None),
):
    db = SessionLocal()
    try:
        common = get_common_context(db)

        seasons_with_results = [
            row[0]
            for row in db.query(RaceResult.season)
            .distinct()
            .order_by(desc(RaceResult.season))
            .all()
        ]
        default_season = (
            seasons_with_results[0]
            if seasons_with_results
            else common["seasons"][0]
        )
        selected_season = (
            season if season in common["seasons"] else default_season
        )

        season_races = (
            db.query(Race)
            .filter_by(season=selected_season)
            .order_by(Race.round_num)
            .all()
        )
        rows = db.query(RaceResult).filter_by(season=selected_season).all()

        finished_rounds = sorted({r.round_num for r in rows})
        completed_races = [
            r for r in season_races if r.round_num in finished_rounds
        ]

        drivers_map: dict[str, dict] = {}
        teams_map: dict[str, dict] = {}
        for row in rows:
            drv = drivers_map.setdefault(
                row.driver_code,
                {
                    "code": row.driver_code,
                    "name": row.driver_name,
                    "team": row.team_name,
                    "color": TEAM_COLORS.get(row.team_name, "#888899"),
                    "points": 0.0,
                    "wins": 0,
                    "podiums": 0,
                },
            )
            drv["team"] = row.team_name
            drv["color"] = TEAM_COLORS.get(row.team_name, "#888899")
            drv["points"] += row.points
            if row.finish_position == 1:
                drv["wins"] += 1
            if 1 <= row.finish_position <= 3:
                drv["podiums"] += 1

            team = teams_map.setdefault(
                row.team_name,
                {
                    "name": row.team_name,
                    "color": TEAM_COLORS.get(row.team_name, "#888899"),
                    "points": 0.0,
                    "wins": 0,
                },
            )
            team["points"] += row.points
            if row.finish_position == 1:
                team["wins"] += 1

        top_drivers = sorted(
            drivers_map.values(),
            key=lambda x: (x["points"], x["wins"]),
            reverse=True,
        )
        top_teams = sorted(
            teams_map.values(),
            key=lambda x: (x["points"], x["wins"]),
            reverse=True,
        )

        selected_race = None
        if completed_races:
            if round_num is not None:
                selected_race = next(
                    (r for r in completed_races if r.round_num == round_num),
                    completed_races[-1],
                )
            else:
                selected_race = completed_races[-1]

        chart = None
        if selected_race is not None:
            race_results = [
                r for r in rows if r.round_num == selected_race.round_num
            ]
            chart = build_position_chart(race_results)

        summary = {
            "total_races": len(season_races),
            "finished_races": len(finished_rounds),
            "leader_driver": top_drivers[0] if top_drivers else None,
            "leader_team": top_teams[0] if top_teams else None,
            "unique_winners": sum(1 for d in top_drivers if d["wins"] > 0),
        }

        return templates.TemplateResponse(
            request=request,
            name="home.html",
            context={
                **common,
                "selected_season": selected_season,
                "summary": summary,
                "top_drivers": top_drivers[:5],
                "top_teams": top_teams[:5],
                "completed_races": completed_races,
                "selected_race": selected_race,
                "chart": chart,
            },
        )
    finally:
        db.close()


@app.get("/schedule", response_class=HTMLResponse)
def schedule_page(request: Request, season: int | None = Query(default=None)):  # страница с расписанием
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
                "all_races": all_races,
            },
        )
    finally:
        db.close()


@app.get("/standings", response_class=HTMLResponse)
def standings_page(request: Request, season: int | None = Query(default=None)):   # страница с зачетами
    db = SessionLocal()
    try:
        common = get_common_context(db)
        seasons_with_results = [
            row[0]
            for row in db.query(RaceResult.season)
            .distinct()
            .order_by(desc(RaceResult.season))
            .all()
        ]
        default_season = (
            seasons_with_results[0]
            if seasons_with_results
            else common["seasons"][0]
        )
        selected_season = (
            season if season in common["seasons"] else default_season
        )

        rows = db.query(RaceResult).filter_by(season=selected_season).all()

        drivers_map: dict[str, dict] = {}
        teams_map: dict[str, dict] = {}

        for row in rows:
            drv = drivers_map.setdefault(
                row.driver_code,
                {
                    "code": row.driver_code,
                    "name": row.driver_name,
                    "team": row.team_name,
                    "color": TEAM_COLORS.get(row.team_name, "#888899"),
                    "points": 0.0,
                    "wins": 0,
                    "podiums": 0,
                },
            )
            drv["team"] = row.team_name
            drv["color"] = TEAM_COLORS.get(row.team_name, "#888899")
            drv["points"] += row.points
            if row.finish_position == 1:
                drv["wins"] += 1
            if 1 <= row.finish_position <= 3:
                drv["podiums"] += 1

            team = teams_map.setdefault(
                row.team_name,
                {
                    "name": row.team_name,
                    "color": TEAM_COLORS.get(row.team_name, "#888899"),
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
        valid_finishes = [r.finish_position for r in results if r.finish_position > 0]
        best_finish = min(valid_finishes) if valid_finishes else "-"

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