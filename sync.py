from datetime import date, datetime, timedelta, timezone
import time
import requests
from sqlalchemy.orm import Session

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

JOLPICA_BASE = "https://api.jolpi.ca/ergast/f1"
OPENF1_BASE = "https://api.openf1.org/v1"
SEASONS = (2025, 2026, 2027)

# Минимальные интервалы между запросами (в секундах), чтобы не упираться в лимиты
MIN_INTERVALS = {
    "jolpica": 0.5,   # не быстрее 2 запросов/сек
    "openf1": 2.2,    # ~27 запросов/мин (лимит бесплатного OpenF1 — 30/мин)
    "meteo": 0.2,     # у Open-Meteo высокий лимит
}
_LAST_REQUEST_AT: dict[str, float] = {}

HTTP = requests.Session()
HTTP.headers.update({"User-Agent": "F1AnalyticsStudentApp/1.0"})

_CHAMPIONS_CACHE: dict[str, int] | None = None

DRIVER_INSTAGRAMS = {
    "VER": "https://www.instagram.com/maxverstappen1/",
    "NOR": "https://www.instagram.com/lando/",
    "PIA": "https://www.instagram.com/oscarpiastri/",
    "LEC": "https://www.instagram.com/charles_leclerc/",
    "HAM": "https://www.instagram.com/lewishamilton/",
    "RUS": "https://www.instagram.com/georgerussell63/",
    "ANT": "https://www.instagram.com/kimi.antonelli/",
    "ALO": "https://www.instagram.com/fernandoalo_oficial/",
    "STR": "https://www.instagram.com/lance_stroll/",
    "GAS": "https://www.instagram.com/pierregasly/",
    "COL": "https://www.instagram.com/francolapinto/",
    "ALB": "https://www.instagram.com/alex_albon/",
    "SAI": "https://www.instagram.com/carlossainz55/",
    "HUL": "https://www.instagram.com/hulkhulkenberg/",
    "BOR": "https://www.instagram.com/gabrielbortoleto_/",
    "OCO": "https://www.instagram.com/estebanocon/",
    "BEA": "https://www.instagram.com/olliebearman/",
    "LAW": "https://www.instagram.com/liamlawson30/",
    "HAD": "https://www.instagram.com/isackhadjar/",
    "TSU": "https://www.instagram.com/yukitsunoda0511/",
    "BOT": "https://www.instagram.com/valtteribottas/",
    "PER": "https://www.instagram.com/schecoperez/",
}

TEAM_INFO = {
    "Mercedes": (
        "Германия",
        "Брэкли, Великобритания",
        "Заводская команда Mercedes-AMG.",
    ),
    "Ferrari": (
        "Италия",
        "Маранелло, Италия",
        "Старейшая команда чемпионата.",
    ),
    "Red Bull": (
        "Австрия",
        "Милтон-Кинс, Великобритания",
        "Топ-команда современной эры.",
    ),
    "McLaren": (
        "Великобритания",
        "Уокинг, Великобритания",
        "Одна из самых титулованных команд.",
    ),
    "Aston Martin": (
        "Великобритания",
        "Сильверстоун, Великобритания",
        "Британская заводская команда.",
    ),
    "Alpine F1 Team": (
        "Франция",
        "Энстоун, Великобритания",
        "Французская заводская команда.",
    ),
    "Williams": (
        "Великобритания",
        "Гроув, Великобритания",
        "Историческая британская команда.",
    ),
    "RB F1 Team": (
        "Италия",
        "Фаэнца, Италия",
        "Младшая команда системы Red Bull.",
    ),
    "Haas F1 Team": (
        "США",
        "Каннаполис, США",
        "Американская команда в Формуле-1.",
    ),
    "Sauber": (
        "Швейцария",
        "Хинвиль, Швейцария",
        "Швейцарская команда, ставшая базой для заводского проекта Audi.",
    ),
    "Audi": (
        "Германия",
        "Нойбург / Хинвиль",
        "Заводская команда Audi в Формуле-1.",
    ),
    "Cadillac F1 Team": (
        "США",
        "Фишерс / Сильверстоун",
        "Американская заводская команда General Motors.",
    ),
}

TEAM_LOGOS = {
    "Mercedes": "https://media.formula1.com/content/dam/fom-website/teams/2025/mercedes-logo.png",
    "Ferrari": "https://media.formula1.com/content/dam/fom-website/teams/2025/ferrari-logo.png",
    "Red Bull": "https://media.formula1.com/content/dam/fom-website/teams/2025/red-bull-racing-logo.png",
    "McLaren": "https://media.formula1.com/content/dam/fom-website/teams/2025/mclaren-logo.png",
    "Aston Martin": "https://media.formula1.com/content/dam/fom-website/teams/2025/aston-martin-logo.png",
    "Alpine F1 Team": "https://media.formula1.com/content/dam/fom-website/teams/2025/alpine-logo.png",
    "Williams": "https://media.formula1.com/content/dam/fom-website/teams/2025/williams-logo.png",
    "RB F1 Team": "https://media.formula1.com/content/dam/fom-website/teams/2025/racing-bulls-logo.png",
    "Haas F1 Team": "https://media.formula1.com/content/dam/fom-website/teams/2025/haas-logo.png",
    "Sauber": "https://media.formula1.com/content/dam/fom-website/teams/2025/kick-sauber-logo.png",
    "Audi": "https://upload.wikimedia.org/wikipedia/commons/9/92/Audi-Logo_2016.svg",
    "Cadillac F1 Team": "https://upload.wikimedia.org/wikipedia/commons/1/1e/Cadillac_logo.svg",
}

WEATHER_CODES = {
    0: "Ясно",
    1: "Преимущественно ясно",
    2: "Переменная облачность",
    3: "Пасмурно",
    45: "Туман",
    51: "Морось",
    61: "Небольшой дождь",
    63: "Дождь",
    65: "Сильный дождь",
    80: "Ливневый дождь",
    95: "Гроза",
}

SCHEDULE_2027_FALLBACK = [
    (1, "Bahrain Grand Prix", "Bahrain International Circuit", "Bahrain", "Sakhir", "2027-03-14", "2027-03-12", "2027-03-13", 26.0325, 50.5106),
    (2, "Saudi Arabian Grand Prix", "Jeddah Corniche Circuit", "Saudi Arabia", "Jeddah", "2027-03-21", "2027-03-19", "2027-03-20", 21.6319, 39.1044),
    (3, "Australian Grand Prix", "Albert Park Grand Prix Circuit", "Australia", "Melbourne", "2027-04-04", "2027-04-02", "2027-04-03", -37.8497, 144.968),
    (4, "Japanese Grand Prix", "Suzuka Circuit", "Japan", "Suzuka", "2027-04-11", "2027-04-09", "2027-04-10", 34.8431, 136.541),
    (5, "Chinese Grand Prix", "Shanghai International Circuit", "China", "Shanghai", "2027-04-18", "2027-04-16", "2027-04-17", 31.3389, 121.22),
    (6, "Miami Grand Prix", "Miami International Autodrome", "USA", "Miami", "2027-05-02", "2027-04-30", "2027-05-01", 25.9581, -80.2389),
    (7, "Canadian Grand Prix", "Circuit Gilles Villeneuve", "Canada", "Montreal", "2027-05-23", "2027-05-21", "2027-05-22", 45.5, -73.5228),
    (8, "Monaco Grand Prix", "Circuit de Monaco", "Monaco", "Monte-Carlo", "2027-06-06", "2027-06-04", "2027-06-05", 43.7347, 7.42056),
    (9, "Portuguese Grand Prix", "Algarve International Circuit", "Portugal", "Portimão", "2027-06-20", "2027-06-18", "2027-06-19", 37.227, -8.6267),
    (10, "British Grand Prix", "Silverstone Circuit", "UK", "Silverstone", "2027-07-04", "2027-07-02", "2027-07-03", 52.0786, -1.01694),
    (11, "Austrian Grand Prix", "Red Bull Ring", "Austria", "Spielberg", "2027-07-11", "2027-07-09", "2027-07-10", 47.2197, 14.7647),
    (12, "Belgian Grand Prix", "Circuit de Spa-Francorchamps", "Belgium", "Spa", "2027-07-25", "2027-07-23", "2027-07-24", 50.4372, 5.97139),
    (13, "Hungarian Grand Prix", "Hungaroring", "Hungary", "Budapest", "2027-08-01", "2027-07-30", "2027-07-31", 47.5789, 19.2486),
    (14, "Italian Grand Prix", "Autodromo Nazionale di Monza", "Italy", "Monza", "2027-09-05", "2027-09-03", "2027-09-04", 45.6156, 9.28111),
    (15, "Spanish Grand Prix", "Madring", "Spain", "Madrid", "2027-09-12", "2027-09-10", "2027-09-11", 40.4656, -3.6163),
    (16, "Azerbaijan Grand Prix", "Baku City Circuit", "Azerbaijan", "Baku", "2027-09-26", "2027-09-24", "2027-09-25", 40.3725, 49.8533),
    (17, "Turkish Grand Prix", "Istanbul Park", "Turkey", "Istanbul", "2027-10-03", "2027-10-01", "2027-10-02", 40.9517, 29.405),
    (18, "Singapore Grand Prix", "Marina Bay Street Circuit", "Singapore", "Singapore", "2027-10-10", "2027-10-08", "2027-10-09", 1.2914, 103.864),
    (19, "United States Grand Prix", "Circuit of the Americas", "USA", "Austin", "2027-10-24", "2027-10-22", "2027-10-23", 30.1328, -97.6411),
    (20, "Mexico City Grand Prix", "Autódromo Hermanos Rodríguez", "Mexico", "Mexico City", "2027-10-31", "2027-10-29", "2027-10-30", 19.4042, -99.0907),
    (21, "São Paulo Grand Prix", "Autódromo José Carlos Pace", "Brazil", "São Paulo", "2027-11-07", "2027-11-05", "2027-11-06", -23.7036, -46.6997),
    (22, "Las Vegas Grand Prix", "Las Vegas Strip Circuit", "USA", "Las Vegas", "2027-11-20", "2027-11-18", "2027-11-19", 36.1147, -115.173),
    (23, "Qatar Grand Prix", "Lusail International Circuit", "Qatar", "Lusail", "2027-12-05", "2027-12-03", "2027-12-04", 25.49, 51.4542),
    (24, "Abu Dhabi Grand Prix", "Yas Marina Circuit", "UAE", "Abu Dhabi", "2027-12-12", "2027-12-10", "2027-12-11", 24.4672, 54.6031),
]


def utc_now() -> datetime:
    """Возвращает текущее время в UTC без устаревшего utcnow()."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def safe_int(value, default: int = 0) -> int:
    """Безопасно переводит значение в int."""
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def format_lap_time(seconds: float | None) -> str:
    """Переводит время круга в секундах в формат М:СС.ммм."""
    if seconds is None:
        return "-"
    minutes = int(seconds // 60)
    rem = seconds % 60
    return f"{minutes}:{rem:06.3f}"


def _safe_get(
    url: str,
    api_name: str,
    params: dict | None = None,
    timeout: int = 15,
) -> requests.Response:
    """Выполняет GET-запрос с гарантированным интервалом и обработкой 429."""
    min_gap = MIN_INTERVALS.get(api_name, 0.5)

    for attempt in range(5):
        elapsed = time.monotonic() - _LAST_REQUEST_AT.get(api_name, 0.0)
        if elapsed < min_gap:
            time.sleep(min_gap - elapsed)

        resp = HTTP.get(url, params=params, timeout=timeout)
        _LAST_REQUEST_AT[api_name] = time.monotonic()

        if resp.status_code == 429:
            retry_after = safe_int(resp.headers.get("Retry-After"), default=0)
            wait_seconds = max(retry_after, 3 * (attempt + 1))
            print(f"[{api_name}] Пауза {wait_seconds} сек по лимиту API...")
            time.sleep(wait_seconds)
            continue

        if resp.status_code == 400:
            raise requests.RequestException(
                f"400 Bad Request на {resp.url} -> {resp.text}"
            )

        resp.raise_for_status()
        return resp

    raise requests.RequestException(f"Не удалось выполнить запрос: {url}")


def seed_2027_fallback(db: Session) -> None:
    """Сохраняет расписание 2027 года из встроенного календаря FIA."""
    for item in SCHEDULE_2027_FALLBACK:
        (
            round_num,
            gp_name,
            circuit_name,
            country,
            locality,
            race_date,
            fp1_date,
            quali_date,
            lat,
            lon,
        ) = item
        race = db.query(Race).filter_by(season=2027, round_num=round_num).first()
        if race is None:
            race = Race(season=2027, round_num=round_num)
            db.add(race)
        race.grand_prix = gp_name
        race.circuit_name = circuit_name
        race.country = country
        race.locality = locality
        race.race_date = race_date
        race.race_time = ""
        race.fp1_date = fp1_date
        race.quali_date = quali_date
        race.lat = lat
        race.lon = lon
    db.commit()


def sync_season_schedule(db: Session, season: int) -> None:
    """Загружает календарь этапов за сезон из Jolpica API (или fallback для 2027)."""
    races = []
    try:
        url = f"{JOLPICA_BASE}/{season}.json"
        response = _safe_get(url, api_name="jolpica")
        races = response.json()["MRData"]["RaceTable"]["Races"]
    except requests.RequestException:
        races = []

    if not races:
        if season == 2027:
            seed_2027_fallback(db)
        return

    for item in races:
        round_num = int(item["round"])
        circuit = item["Circuit"]
        location = circuit["Location"]

        race = (
            db.query(Race)
            .filter_by(season=season, round_num=round_num)
            .first()
        )
        if race is None:
            race = Race(season=season, round_num=round_num)
            db.add(race)

        race.grand_prix = item["raceName"]
        race.circuit_name = circuit["circuitName"]
        race.country = location["country"]
        race.locality = location.get("locality", "")
        race.race_date = item["date"]
        race.race_time = item.get("time", "").replace("Z", " UTC")
        race.fp1_date = item.get("FirstPractice", {}).get("date", "")
        race.quali_date = item.get("Qualifying", {}).get("date", "")
        race.lat = float(location["lat"]) if location.get("lat") else None
        race.lon = float(location["long"]) if location.get("long") else None

    db.commit()


def _save_race_results_batch(
    db: Session,
    season: int,
    races_data: list[dict],
    existing_results: set[tuple[int, str]],
    drivers_cache: dict[str, Driver],
    teams_cache: dict[str, Team],
) -> None:
    """Сохраняет пакет результатов гонок в БД без дублей."""
    for race_item in races_data:
        round_num = safe_int(race_item.get("round"))
        for res in race_item.get("Results", []):
            drv = res["Driver"]
            team = res["Constructor"]
            code = drv.get("code") or drv["familyName"][:3].upper()
            full_name = f"{drv['givenName']} {drv['familyName']}"
            team_name = team["name"]

            if (round_num, code) not in existing_results:
                db.add(
                    RaceResult(
                        season=season,
                        round_num=round_num,
                        driver_code=code,
                        driver_name=full_name,
                        team_name=team_name,
                        grid_position=safe_int(res.get("grid")),
                        finish_position=safe_int(res.get("position")),
                        points=float(res.get("points", 0.0)),
                        laps=safe_int(res.get("laps")),
                        status=res.get("status", ""),
                        race_time=res.get("Time", {}).get("time", ""),
                    )
                )
                existing_results.add((round_num, code))

            driver_row = drivers_cache.get(code)
            if driver_row is None:
                driver_row = Driver(code=code, full_name=full_name)
                db.add(driver_row)
                drivers_cache[code] = driver_row

            driver_row.driver_id = drv.get("driverId", "")
            driver_row.full_name = full_name
            if drv.get("permanentNumber"):
                driver_row.car_number = safe_int(drv["permanentNumber"])
            driver_row.nationality = drv.get("nationality", "")
            driver_row.date_of_birth = drv.get("dateOfBirth", "")
            driver_row.current_team = team_name
            driver_row.instagram_url = DRIVER_INSTAGRAMS.get(code, "")

            team_row = teams_cache.get(team_name)
            if team_row is None:
                info = TEAM_INFO.get(
                    team_name, (team.get("nationality", ""), "", "")
                )
                team_row = Team(
                    name=team_name,
                    nationality=info[0] or team.get("nationality", ""),
                    base_city=info[1],
                    description=info[2],
                    logo_url=TEAM_LOGOS.get(team_name, ""),
                )
                db.add(team_row)
                teams_cache[team_name] = team_row
            elif not team_row.logo_url and team_name in TEAM_LOGOS:
                team_row.logo_url = TEAM_LOGOS[team_name]


def sync_season_results(db: Session, season: int) -> None:
    """Полностью загружает результаты сезона из Jolpica API."""
    existing_results = {
        (r.round_num, r.driver_code)
        for r in db.query(RaceResult.round_num, RaceResult.driver_code)
        .filter_by(season=season)
        .all()
    }
    drivers_cache = {d.code: d for d in db.query(Driver).all()}
    teams_cache = {t.name: t for t in db.query(Team).all()}

    offset = 0
    limit = 100

    while True:
        url = f"{JOLPICA_BASE}/{season}/results.json"
        response = _safe_get(
            url,
            api_name="jolpica",
            params={"limit": limit, "offset": offset},
        )
        mr_data = response.json()["MRData"]
        total = int(mr_data["total"])
        races = mr_data["RaceTable"]["Races"]
        if not races:
            break

        _save_race_results_batch(
            db, season, races, existing_results, drivers_cache, teams_cache
        )
        db.commit()

        offset += limit
        if offset >= total:
            break


def sync_single_round(db: Session, season: int, round_num: int) -> None:
    """Точечно загружает результаты одного нового этапа."""
    url = f"{JOLPICA_BASE}/{season}/{round_num}/results.json"
    try:
        response = _safe_get(url, api_name="jolpica")
    except requests.RequestException:
        return

    races = response.json()["MRData"]["RaceTable"]["Races"]
    if not races:
        return

    existing_results = {
        (r.round_num, r.driver_code)
        for r in db.query(RaceResult.round_num, RaceResult.driver_code)
        .filter_by(season=season, round_num=round_num)
        .all()
    }
    drivers_cache = {d.code: d for d in db.query(Driver).all()}
    teams_cache = {t.name: t for t in db.query(Team).all()}

    _save_race_results_batch(
        db, season, races, existing_results, drivers_cache, teams_cache
    )
    db.commit()


def get_pending_passed_rounds(db: Session) -> list[tuple[int, int]]:
    """Возвращает этапы, дата которых прошла, но результатов ещё нет в БД."""
    today_str = date.today().isoformat()
    passed_races = (
        db.query(Race.season, Race.round_num)
        .filter(Race.race_date <= today_str)
        .all()
    )
    existing_rounds = {
        (row[0], row[1])
        for row in db.query(RaceResult.season, RaceResult.round_num)
        .distinct()
        .all()
    }
    return [
        (season, rnd)
        for season, rnd in passed_races
        if (season, rnd) not in existing_rounds
    ]


def get_next_race(db: Session) -> Race | None:
    """Находит ближайший предстоящий этап по календарю."""
    today_str = date.today().isoformat()
    return (
        db.query(Race)
        .filter(Race.race_date >= today_str)
        .order_by(Race.race_date)
        .first()
    )


def sync_if_needed(
    db: Session,
    seasons: tuple[int, ...] = SEASONS,
    force: bool = False,
) -> bool:
    """Обновляет БД только при пустых сезонах или после даты нового этапа."""
    existing_seasons = {row[0] for row in db.query(Race.season).distinct().all()}
    missing_seasons = [s for s in seasons if s not in existing_seasons]

    if force:
        for season in seasons:
            sync_season_schedule(db, season)
            if season <= date.today().year:
                sync_season_results(db, season)
        db.add(SyncLog(last_sync_at=utc_now()))
        db.commit()
        return True

    updated = False

    if missing_seasons:
        for season in missing_seasons:
            sync_season_schedule(db, season)
            if season <= date.today().year:
                sync_season_results(db, season)
        updated = True

    pending_rounds = get_pending_passed_rounds(db)
    if pending_rounds:
        last_log = db.query(SyncLog).order_by(SyncLog.id.desc()).first()
        recently_checked = (
            last_log is not None
            and utc_now() - last_log.last_sync_at < timedelta(hours=3)
        )
        if not recently_checked or updated:
            if len(pending_rounds) > 5:
                seasons_to_fill = sorted({s for s, _ in pending_rounds})
                for s in seasons_to_fill:
                    sync_season_results(db, s)
            else:
                for s, rnd in pending_rounds:
                    sync_single_round(db, s, rnd)
            updated = True

    if updated:
        db.add(SyncLog(last_sync_at=utc_now()))
        db.commit()

    return updated


def get_stage_weather(db: Session, race: Race) -> dict | None:
    """Берёт погоду этапа из кэша БД или запрашивает у Open-Meteo."""
    if race.lat is None or race.lon is None:
        return None

    race_day = date.fromisoformat(race.race_date)
    today = date.today()
    days_ahead = (race_day - today).days

    cached = (
        db.query(WeatherCache)
        .filter_by(season=race.season, round_num=race.round_num)
        .first()
    )
    if cached is not None:
        is_past = days_ahead < 0
        is_fresh = utc_now() - cached.updated_at < timedelta(hours=6)
        if is_past or is_fresh:
            return {
                "mode": cached.mode,
                "temp_max": cached.temp_max,
                "temp_min": cached.temp_min,
                "wind_max": cached.wind_max,
                "precip_prob": cached.precip_prob,
                "precip_sum": cached.precip_sum,
                "condition": cached.condition,
            }

    try:
        if 0 <= days_ahead <= 15:
            url = "https://api.open-meteo.com/v1/forecast"
            params = {
                "latitude": race.lat,
                "longitude": race.lon,
                "daily": (
                    "temperature_2m_max,temperature_2m_min,"
                    "precipitation_probability_max,wind_speed_10m_max,"
                    "weather_code"
                ),
                "timezone": "auto",
                "start_date": race.race_date,
                "end_date": race.race_date,
            }
            mode = "Прогноз на день гонки"
        elif days_ahead < 0:
            url = "https://archive-api.open-meteo.com/v1/archive"
            params = {
                "latitude": race.lat,
                "longitude": race.lon,
                "daily": (
                    "temperature_2m_max,temperature_2m_min,"
                    "precipitation_sum,wind_speed_10m_max,weather_code"
                ),
                "timezone": "auto",
                "start_date": race.race_date,
                "end_date": race.race_date,
            }
            mode = "Погода в день гонки (архив)"
        else:
            url = "https://api.open-meteo.com/v1/forecast"
            params = {
                "latitude": race.lat,
                "longitude": race.lon,
                "daily": (
                    "temperature_2m_max,temperature_2m_min,"
                    "precipitation_probability_max,wind_speed_10m_max,"
                    "weather_code"
                ),
                "timezone": "auto",
                "forecast_days": 1,
            }
            mode = "Текущий прогноз на трассе"

        resp = _safe_get(url, api_name="meteo", params=params, timeout=10)
        daily = resp.json().get("daily", {})
        if not daily or not daily.get("temperature_2m_max"):
            return None

        code = daily.get("weather_code", [0])[0]
        weather_data = {
            "mode": mode,
            "temp_max": daily["temperature_2m_max"][0],
            "temp_min": daily["temperature_2m_min"][0],
            "wind_max": daily.get("wind_speed_10m_max", [None])[0],
            "precip_prob": daily.get("precipitation_probability_max", [None])[0],
            "precip_sum": daily.get("precipitation_sum", [None])[0],
            "condition": WEATHER_CODES.get(code, "Облачно"),
        }

        if cached is None:
            cached = WeatherCache(season=race.season, round_num=race.round_num)
            db.add(cached)
        cached.mode = weather_data["mode"]
        cached.condition = weather_data["condition"]
        cached.temp_min = weather_data["temp_min"]
        cached.temp_max = weather_data["temp_max"]
        cached.wind_max = weather_data["wind_max"]
        cached.precip_prob = weather_data["precip_prob"]
        cached.precip_sum = weather_data["precip_sum"]
        cached.updated_at = utc_now()
        db.commit()

        return weather_data
    except requests.RequestException:
        return None


def _fetch_jolpica_total(path: str) -> int:
    """Возвращает общее число записей (MRData.total) по эндпоинту Jolpica."""
    url = f"{JOLPICA_BASE}/{path}"
    response = _safe_get(url, api_name="jolpica", params={"limit": 1})
    return int(response.json()["MRData"]["total"])


def _get_champions_map() -> dict[str, int]:
    """Загружает количество титулов по всем чемпионам Ф1 одним запросом."""
    global _CHAMPIONS_CACHE
    if _CHAMPIONS_CACHE is not None:
        return _CHAMPIONS_CACHE

    result: dict[str, int] = {}
    url = f"{JOLPICA_BASE}/driverStandings/1.json"
    try:
        response = _safe_get(url, api_name="jolpica", params={"limit": 100})
        standings_lists = (
            response.json()["MRData"]["StandingsTable"]["StandingsLists"]
        )
        for season_entry in standings_lists:
            for standing in season_entry.get("DriverStandings", []):
                d_id = standing.get("Driver", {}).get("driverId")
                if d_id:
                    result[d_id] = result.get(d_id, 0) + 1
    except requests.RequestException as exc:
        print(f"Не удалось загрузить таблицу чемпионов: {exc}")

    _CHAMPIONS_CACHE = result
    return result


def _resolve_driver_id(db: Session, driver: Driver) -> str:
    """Находит driver_id через список пилотов Jolpica, если он пуст в БД."""
    if driver.driver_id:
        return driver.driver_id

    for season in (2026, 2025):
        try:
            resp = _safe_get(
                f"{JOLPICA_BASE}/{season}/drivers.json",
                api_name="jolpica",
            )
            drivers_list = resp.json()["MRData"]["DriverTable"]["Drivers"]
            for item in drivers_list:
                code = (item.get("code") or "").upper()
                if code == driver.code.upper():
                    driver.driver_id = item["driverId"]
                    db.commit()
                    return driver.driver_id
        except requests.RequestException:
            continue
    return ""


def get_or_fetch_driver_career(db: Session, driver: Driver) -> dict | None:
    """Берёт карьерную статистику пилота из БД или загружает из Jolpica API."""
    d_id = _resolve_driver_id(db, driver)
    if not d_id:
        print(f"Не удалось найти driver_id для пилота {driver.code}")
        return None

    last_log = db.query(SyncLog).order_by(SyncLog.id.desc()).first()
    is_fresh = (
        driver.career_races is not None
        and driver.career_updated_at is not None
        and (
            last_log is None
            or driver.career_updated_at >= last_log.last_sync_at
        )
    )
    if is_fresh:
        return {
            "races": driver.career_races,
            "wins": driver.career_wins,
            "podiums": driver.career_podiums,
            "poles": driver.career_poles,
            "titles": driver.career_titles,
        }

    try:
        races = _fetch_jolpica_total(f"drivers/{d_id}/results.json")
        wins = _fetch_jolpica_total(f"drivers/{d_id}/results/1.json")
        second = _fetch_jolpica_total(f"drivers/{d_id}/results/2.json")
        third = _fetch_jolpica_total(f"drivers/{d_id}/results/3.json")
        poles = _fetch_jolpica_total(f"drivers/{d_id}/qualifying/1.json")
        titles = _get_champions_map().get(d_id, 0)
    except requests.RequestException as exc:
        print(f"Ошибка загрузки карьеры {d_id}: {exc}")
        if driver.career_races is None:
            return None
        return {
            "races": driver.career_races,
            "wins": driver.career_wins,
            "podiums": driver.career_podiums,
            "poles": driver.career_poles,
            "titles": driver.career_titles,
        }

    driver.career_races = races
    driver.career_wins = wins
    driver.career_podiums = wins + second + third
    driver.career_poles = poles
    driver.career_titles = titles
    driver.career_updated_at = utc_now()
    db.commit()

    return {
        "races": driver.career_races,
        "wins": driver.career_wins,
        "podiums": driver.career_podiums,
        "poles": driver.career_poles,
        "titles": driver.career_titles,
    }


def sync_all_driver_careers(
    db: Session,
    force_refresh: bool = False,
) -> None:
    """Скачивает карьерную статистику для всех пилотов из БД."""
    drivers = db.query(Driver).order_by(Driver.code).all()
    total = len(drivers)

    for idx, driver in enumerate(drivers, start=1):
        if not force_refresh and driver.career_races is not None:
            continue

        print(f"[Карьера {idx}/{total}] Загрузка {driver.code}...")
        if force_refresh:
            driver.career_updated_at = None
        get_or_fetch_driver_career(db, driver)


def sync_all_weather(db: Session) -> None:
    """Скачивает погоду для всех прошедших и ближайших этапов в WeatherCache."""
    today = date.today()
    limit_date = (today + timedelta(days=15)).isoformat()
    races = (
        db.query(Race)
        .filter(Race.race_date <= limit_date)
        .order_by(Race.season, Race.round_num)
        .all()
    )
    cached_keys = {
        (w.season, w.round_num)
        for w in db.query(WeatherCache.season, WeatherCache.round_num).all()
    }

    for race in races:
        is_past = race.race_date < today.isoformat()
        if is_past and (race.season, race.round_num) in cached_keys:
            continue

        print(f"[Погода] {race.season} Этап {race.round_num}: {race.grand_prix}")
        get_stage_weather(db, race)


def sync_driver_photos_and_logos(db: Session) -> None:
    """Обновляет логотипы команд и загружает фото пилотов из OpenF1 API."""
    for team in db.query(Team).all():
        if not team.logo_url and team.name in TEAM_LOGOS:
            team.logo_url = TEAM_LOGOS[team.name]
    db.commit()

    drivers_without_photo = (
        db.query(Driver)
        .filter((Driver.photo_url.is_(None)) | (Driver.photo_url == ""))
        .all()
    )
    if not drivers_without_photo:
        return

    print("[Медиа] Загрузка фотографий пилотов из OpenF1...")
    by_code = {d.code.upper(): d for d in drivers_without_photo}

    try:
        resp = _safe_get(
            f"{OPENF1_BASE}/drivers",
            api_name="openf1",
            params={"session_key": "latest"},
        )
        items = resp.json()
    except requests.RequestException as exc:
        print(f"[Медиа] Ошибка OpenF1: {exc}")
        return

    updated_count = 0
    for item in items:
        code = (item.get("name_acronym") or "").upper()
        headshot = item.get("headshot_url") or ""
        if code in by_code and headshot:
            clean_url = headshot.split(".transform/")[0]
            by_code[code].photo_url = clean_url
            updated_count += 1

    db.commit()
    print(f"[Медиа] Сохранено фотографий пилотов: {updated_count}")


def sync_all_practices(
    db: Session,
    seasons: tuple[int, ...] = (2025, 2026),
) -> None:
    """Скачивает результаты практик (FP1-FP3) для всех прошедших этапов."""
    today = date.today()
    cached_rounds = {
        (p.season, p.round_num)
        for p in db.query(
            PracticeResult.season, PracticeResult.round_num
        )
        .distinct()
        .all()
    }

    for season in seasons:
        races = (
            db.query(Race)
            .filter(Race.season == season, Race.race_date <= today.isoformat())
            .order_by(Race.round_num)
            .all()
        )
        missing_races = [
            r for r in races if (r.season, r.round_num) not in cached_rounds
        ]
        if not missing_races:
            continue

        try:
            sess_resp = _safe_get(
                f"{OPENF1_BASE}/sessions",
                api_name="openf1",
                params={"season_year": season, "session_type": "Practice"},
            )
            all_sessions = sess_resp.json()
        except requests.RequestException as exc:
            print(f"[Практики {season}] Ошибка OpenF1: {exc}")
            continue

        for race in missing_races:
            race_day = date.fromisoformat(race.race_date)
            matched = []
            for s in all_sessions:
                start_str = s.get("date_start", "")[:10]
                if not start_str:
                    continue
                sess_day = date.fromisoformat(start_str)
                if 0 <= (race_day - sess_day).days <= 3:
                    matched.append(s)

            if not matched:
                continue

            print(
                f"[Практики] {season} Этап {race.round_num}: {race.grand_prix}"
            )
            for s in matched:
                s_key = s["session_key"]
                s_name = s["session_name"]
                try:
                    d_resp = _safe_get(
                        f"{OPENF1_BASE}/drivers",
                        api_name="openf1",
                        params={"session_key": s_key},
                    )
                    l_resp = _safe_get(
                        f"{OPENF1_BASE}/laps",
                        api_name="openf1",
                        params={"session_key": s_key},
                    )
                except requests.RequestException as exc:
                    print(f"  Пропуск {s_name}: {exc}")
                    continue

                drivers_map = {
                    d["driver_number"]: d for d in d_resp.json()
                }
                best_laps: dict[int, float] = {}
                laps_count: dict[int, int] = {}

                for lap in l_resp.json():
                    num = lap.get("driver_number")
                    dur = lap.get("lap_duration")
                    if num is None:
                        continue
                    laps_count[num] = laps_count.get(num, 0) + 1
                    if dur is not None and (
                        num not in best_laps or dur < best_laps[num]
                    ):
                        best_laps[num] = dur

                sorted_nums = sorted(best_laps, key=lambda n: best_laps[n])
                for pos, num in enumerate(sorted_nums, start=1):
                    d_info = drivers_map.get(num, {})
                    db.add(
                        PracticeResult(
                            season=season,
                            round_num=race.round_num,
                            session_name=s_name,
                            position=pos,
                            driver_number=num,
                            driver_code=d_info.get("name_acronym", ""),
                            driver_name=d_info.get("full_name", f"Пилот #{num}"),
                            team_name=d_info.get("team_name", ""),
                            best_lap=format_lap_time(best_laps[num]),
                            laps_count=laps_count.get(num, 0),
                        )
                    )

            db.commit()


def sync_everything(db: Session, force: bool = False) -> bool:
    """Полная синхронизация: этапы, результаты, карьеры, фото, погода и практики."""
    races_updated = sync_if_needed(db, force=force)
    sync_driver_photos_and_logos(db)
    sync_all_driver_careers(db, force_refresh=races_updated or force)
    sync_all_weather(db)
    sync_all_practices(db)
    return races_updated


if __name__ == "__main__":
    init_db()
    session = SessionLocal()
    try:
        print("Запуск полной загрузки данных в локальную БД...")
        sync_everything(session, force=False)
        print("Готово! Вся информация сохранена в f1_analytics.db.")
    finally:
        session.close()