"""Curb parking API:  uvicorn app:app --app-dir backend

Interactive docs are at /docs.
"""
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import FastAPI, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from db import DATABASE_URL
from queries import NEARBY, nearby_params

ROOT = Path(__file__).parent.parent
NEW_YORK = ZoneInfo("America/New_York")
PARKABLE = ["open", "metered"]
EVERY_STATUS = PARKABLE + ["restricted", "unknown"]


@asynccontextmanager
async def lifespan(app):
    with ConnectionPool(DATABASE_URL, min_size=1, max_size=10, kwargs={"row_factory": dict_row}) as pool:
        app.state.pool = pool
        yield


app = FastAPI(
    title="NYC curb parking API",
    description="Where can I park near here, and until when? Read from NYC DOT parking signs.",
    lifespan=lifespan,
)
# Read-only public data, so the GitHub Pages map or any other site may call it
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET"])


@app.get("/parking/nearby")
def parking_nearby(
    request: Request,
    lat: Annotated[float, Query(ge=40.4, le=41.0, description="Latitude", examples=[40.7780])],
    lng: Annotated[float, Query(ge=-74.3, le=-73.6, description="Longitude", examples=[-73.9540])],
    at: Annotated[datetime | None, Query(
        description="When you arrive, in New York time unless it has an offset. Defaults to now.",
        examples=["2026-07-14T15:00"])] = None,
    stay_minutes: Annotated[int, Query(ge=0, le=1440, description="Only curb that stays legal this long")] = 0,
    radius_m: Annotated[float, Query(gt=0, le=1000)] = 250,
    show: Literal["parkable", "all"] = "parkable",
    limit: Annotated[int, Query(ge=1, le=500)] = 25,
):
    """Curb near a point where an ordinary car can park, nearest first, as GeoJSON.

    `parkable_until` is when the next restriction starts, or null if the signs post none.
    """
    at = at or datetime.now(NEW_YORK)
    at = at.astimezone(NEW_YORK) if at.tzinfo else at.replace(tzinfo=NEW_YORK)
    at = at.replace(second=0, microsecond=0)

    statuses = PARKABLE if show == "parkable" else EVERY_STATUS
    with request.app.state.pool.connection() as conn:
        rows = conn.execute(NEARBY, nearby_params(lat, lng, at, radius_m, stay_minutes, statuses, limit)).fetchall()

    features = []
    for row in rows:
        geometry, minutes_left = row.pop("geometry"), row.pop("minutes_left")
        row["parkable_until"] = None if minutes_left is None else (at + timedelta(minutes=minutes_left)).isoformat()
        features.append({"type": "Feature", "id": row.pop("id"), "geometry": geometry, "properties": row})
    return {"type": "FeatureCollection", "at": at.isoformat(), "features": features}


@app.get("/health")
def health(request: Request):
    with request.app.state.pool.connection() as conn:
        return {"zones": conn.execute("SELECT count(*) AS n FROM zones").fetchone()["n"]}


# The map itself, on the same address as the API so that its "Find parking here" button can call it.
# Files are named one by one: serving the whole folder would also publish .git and the backend's source.
@app.get("/", include_in_schema=False)
def index():
    return FileResponse(ROOT / "index.html")


@app.get("/{script}.js", include_in_schema=False)
def script(script: Literal["rules", "search", "nearby"]):
    return FileResponse(ROOT / f"{script}.js")


app.mount("/zones", StaticFiles(directory=ROOT / "zones"), name="zones")
