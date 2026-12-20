import json
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel

from backend.app.db.threaded_connection_pool import get_db_connection
from backend.app.stats.auth import (
    SESSION_COOKIE_NAME,
    check_login_rate_limit,
    clear_failed_logins,
    clear_session_cookie,
    is_admin_configured,
    record_failed_login,
    require_stats_auth,
    set_session_cookie,
    verify_admin_password,
    verify_session_token,
)
from backend.app.stats.collector import is_bot_user_agent, stats_collector

router = APIRouter()

ALLOWED_EVENT_TYPES = {"view", "action"}


class LoginPayload(BaseModel):
    password: str


class UIEventPayload(BaseModel):
    event_type: str
    event_name: str
    target: Optional[str] = ""
    is_logged_in: bool = False


@router.post("/events", status_code=204)
async def ingest_ui_event(request: Request) -> Response:
    """Non-blocking, anonymous UI event ingestion endpoint (supports sendBeacon)."""
    try:
        ua = request.headers.get("user-agent")
        if is_bot_user_agent(ua):
            return Response(status_code=204)

        raw_body = await request.body()
        if not raw_body or len(raw_body) > 2048:
            return Response(status_code=204)

        data = json.loads(raw_body.decode("utf-8"))
        event_type = str(data.get("event_type", "")).strip().lower()
        event_name = str(data.get("event_name", "")).strip()
        target = str(data.get("target", "") or "").strip()
        is_logged_in = bool(data.get("is_logged_in", False))

        if event_type in ALLOWED_EVENT_TYPES and event_name:
            stats_collector.enqueue_ui_event(
                event_type=event_type,
                event_name=event_name,
                target=target,
                is_logged_in=is_logged_in,
            )
    except Exception:
        pass
    return Response(status_code=204)


@router.post("/stats-api/login")
def stats_login(payload: LoginPayload, request: Request, response: Response):
    if not is_admin_configured():
        raise HTTPException(
            status_code=503,
            detail="ADMIN_PASSWORD is not configured on the server.",
        )

    check_login_rate_limit(request)

    if not verify_admin_password(payload.password):
        record_failed_login(request)
        raise HTTPException(status_code=401, detail="Invalid password.")

    clear_failed_logins(request)
    set_session_cookie(request, response)
    return {"authenticated": True}


@router.post("/stats-api/logout")
def stats_logout(request: Request, response: Response):
    clear_session_cookie(request, response)
    return {"authenticated": False}


@router.get("/stats-api/session")
def stats_session(request: Request):
    token = request.cookies.get(SESSION_COOKIE_NAME)
    return {
        "authenticated": verify_session_token(token),
        "configured": is_admin_configured(),
    }


def _get_range_cutoff(range_key: str) -> Optional[datetime]:
    now = datetime.now(timezone.utc)
    if range_key == "24h":
        return now - timedelta(hours=24)
    if range_key == "7d":
        return now - timedelta(days=7)
    if range_key == "30d":
        return now - timedelta(days=30)
    return None


@router.get("/stats-api/overview")
def stats_overview(
    range: str = Query("7d", pattern="^(24h|7d|30d|all)$"),
    _: None = Depends(require_stats_auth),
):
    cutoff = _get_range_cutoff(range)
    use_daily = range in ("30d", "all")

    with get_db_connection() as conn:
        with conn.cursor() as cur:
            # 1. KPI Summary from hourly aggregates
            if cutoff is not None:
                cur.execute(
                    """
                    SELECT
                        COALESCE(SUM(total_count), 0),
                        COALESCE(SUM(status_2xx), 0),
                        COALESCE(SUM(status_4xx), 0),
                        COALESCE(SUM(status_5xx), 0),
                        COALESCE(SUM(total_duration_ms), 0),
                        COALESCE(SUM(CASE WHEN is_logged_in THEN total_count ELSE 0 END), 0),
                        COALESCE(SUM(CASE WHEN NOT is_logged_in THEN total_count ELSE 0 END), 0)
                    FROM public.stats_api_hourly
                    WHERE bucket_hour >= %s
                    """,
                    (cutoff,),
                )
            else:
                cur.execute(
                    """
                    SELECT
                        COALESCE(SUM(total_count), 0),
                        COALESCE(SUM(status_2xx), 0),
                        COALESCE(SUM(status_4xx), 0),
                        COALESCE(SUM(status_5xx), 0),
                        COALESCE(SUM(total_duration_ms), 0),
                        COALESCE(SUM(CASE WHEN is_logged_in THEN total_count ELSE 0 END), 0),
                        COALESCE(SUM(CASE WHEN NOT is_logged_in THEN total_count ELSE 0 END), 0)
                    FROM public.stats_api_hourly
                    """
                )
            row = cur.fetchone()
            total_api, s2xx, s4xx, s5xx, sum_dur, logged_in_api, anon_api = [int(x or 0) for x in row]
            avg_latency_ms = round(sum_dur / total_api, 1) if total_api > 0 else 0.0

            # P95 latency from raw events (bounded by time cutoff)
            if cutoff is not None:
                cur.execute(
                    """
                    SELECT COALESCE(PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY duration_ms), 0)
                    FROM public.stats_api_events
                    WHERE created_at >= %s
                    """,
                    (cutoff,),
                )
            else:
                cur.execute(
                    """
                    SELECT COALESCE(PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY duration_ms), 0)
                    FROM public.stats_api_events
                    """
                )
            p95_latency_ms = round(float(cur.fetchone()[0] or 0), 1)

            # Total UI events
            if cutoff is not None:
                cur.execute(
                    """
                    SELECT
                        COALESCE(SUM(total_count), 0),
                        COALESCE(SUM(CASE WHEN is_logged_in THEN total_count ELSE 0 END), 0)
                    FROM public.stats_ui_hourly
                    WHERE bucket_hour >= %s
                    """,
                    (cutoff,),
                )
            else:
                cur.execute(
                    """
                    SELECT
                        COALESCE(SUM(total_count), 0),
                        COALESCE(SUM(CASE WHEN is_logged_in THEN total_count ELSE 0 END), 0)
                    FROM public.stats_ui_hourly
                    """
                )
            ui_row = cur.fetchone()
            total_ui = int(ui_row[0] or 0)
            logged_in_ui = int(ui_row[1] or 0)

            # 2. Time series (hourly or daily)
            trunc_unit = "day" if use_daily else "hour"
            if cutoff is not None:
                cur.execute(
                    f"""
                    SELECT
                        date_trunc('{trunc_unit}', bucket_hour) AS bucket,
                        SUM(total_count) AS total,
                        SUM(status_2xx) AS s2xx,
                        SUM(status_4xx) AS s4xx,
                        SUM(status_5xx) AS s5xx,
                        SUM(total_duration_ms) AS sum_dur,
                        SUM(CASE WHEN is_logged_in THEN total_count ELSE 0 END) AS logged_in,
                        SUM(CASE WHEN NOT is_logged_in THEN total_count ELSE 0 END) AS anonymous
                    FROM public.stats_api_hourly
                    WHERE bucket_hour >= %s
                    GROUP BY bucket
                    ORDER BY bucket ASC
                    """,
                    (cutoff,),
                )
            else:
                cur.execute(
                    f"""
                    SELECT
                        date_trunc('{trunc_unit}', bucket_hour) AS bucket,
                        SUM(total_count) AS total,
                        SUM(status_2xx) AS s2xx,
                        SUM(status_4xx) AS s4xx,
                        SUM(status_5xx) AS s5xx,
                        SUM(total_duration_ms) AS sum_dur,
                        SUM(CASE WHEN is_logged_in THEN total_count ELSE 0 END) AS logged_in,
                        SUM(CASE WHEN NOT is_logged_in THEN total_count ELSE 0 END) AS anonymous
                    FROM public.stats_api_hourly
                    GROUP BY bucket
                    ORDER BY bucket ASC
                    """
                )

            timeseries = []
            for r in cur.fetchall():
                t_count = int(r[1] or 0)
                t_dur = int(r[5] or 0)
                timeseries.append(
                    {
                        "bucket": r[0].isoformat(),
                        "total": t_count,
                        "status_2xx": int(r[2] or 0),
                        "status_4xx": int(r[3] or 0),
                        "status_5xx": int(r[4] or 0),
                        "avg_latency_ms": round(t_dur / t_count, 1) if t_count > 0 else 0.0,
                        "logged_in": int(r[6] or 0),
                        "anonymous": int(r[7] or 0),
                    }
                )

            # 3. Endpoints breakdown
            if cutoff is not None:
                cur.execute(
                    """
                    SELECT
                        endpoint,
                        method,
                        SUM(total_count) AS total,
                        SUM(status_2xx) AS s2xx,
                        SUM(status_4xx) AS s4xx,
                        SUM(status_5xx) AS s5xx,
                        SUM(total_duration_ms) AS sum_dur,
                        MAX(max_duration_ms) AS max_dur,
                        SUM(CASE WHEN is_logged_in THEN total_count ELSE 0 END) AS logged_in
                    FROM public.stats_api_hourly
                    WHERE bucket_hour >= %s
                    GROUP BY endpoint, method
                    ORDER BY total DESC
                    LIMIT 50
                    """,
                    (cutoff,),
                )
            else:
                cur.execute(
                    """
                    SELECT
                        endpoint,
                        method,
                        SUM(total_count) AS total,
                        SUM(status_2xx) AS s2xx,
                        SUM(status_4xx) AS s4xx,
                        SUM(status_5xx) AS s5xx,
                        SUM(total_duration_ms) AS sum_dur,
                        MAX(max_duration_ms) AS max_dur,
                        SUM(CASE WHEN is_logged_in THEN total_count ELSE 0 END) AS logged_in
                    FROM public.stats_api_hourly
                    GROUP BY endpoint, method
                    ORDER BY total DESC
                    LIMIT 50
                    """
                )

            endpoints = []
            for r in cur.fetchall():
                t_count = int(r[2] or 0)
                t_dur = int(r[6] or 0)
                l_in = int(r[8] or 0)
                endpoints.append(
                    {
                        "endpoint": r[0],
                        "method": r[1],
                        "total": t_count,
                        "status_2xx": int(r[3] or 0),
                        "status_4xx": int(r[4] or 0),
                        "status_5xx": int(r[5] or 0),
                        "avg_latency_ms": round(t_dur / t_count, 1) if t_count > 0 else 0.0,
                        "max_latency_ms": int(r[7] or 0),
                        "logged_in_pct": round((l_in / t_count) * 100, 1) if t_count > 0 else 0.0,
                    }
                )

            # 4. UI Views & Actions breakdown
            if cutoff is not None:
                cur.execute(
                    """
                    SELECT
                        event_type,
                        event_name,
                        target,
                        SUM(total_count) AS total,
                        SUM(CASE WHEN is_logged_in THEN total_count ELSE 0 END) AS logged_in
                    FROM public.stats_ui_hourly
                    WHERE bucket_hour >= %s
                    GROUP BY event_type, event_name, target
                    ORDER BY total DESC
                    LIMIT 40
                    """,
                    (cutoff,),
                )
            else:
                cur.execute(
                    """
                    SELECT
                        event_type,
                        event_name,
                        target,
                        SUM(total_count) AS total,
                        SUM(CASE WHEN is_logged_in THEN total_count ELSE 0 END) AS logged_in
                    FROM public.stats_ui_hourly
                    GROUP BY event_type, event_name, target
                    ORDER BY total DESC
                    LIMIT 40
                    """
                )

            ui_views = []
            ui_actions = []
            for r in cur.fetchall():
                entry = {
                    "name": r[1],
                    "target": r[2] or "",
                    "label": f"{r[1]} ({r[2]})" if r[2] else r[1],
                    "total": int(r[3] or 0),
                    "logged_in": int(r[4] or 0),
                }
                if r[0] == "view":
                    ui_views.append(entry)
                else:
                    ui_actions.append(entry)

    return {
        "range": range,
        "granularity": "day" if use_daily else "hour",
        "kpi": {
            "total_api_requests": total_api,
            "status_2xx": s2xx,
            "status_4xx": s4xx,
            "status_5xx": s5xx,
            "success_rate": round((s2xx / total_api) * 100, 1) if total_api > 0 else 100.0,
            "avg_latency_ms": avg_latency_ms,
            "p95_latency_ms": p95_latency_ms,
            "logged_in_requests": logged_in_api,
            "anonymous_requests": anon_api,
            "logged_in_pct": round((logged_in_api / total_api) * 100, 1) if total_api > 0 else 0.0,
            "total_ui_events": total_ui,
            "logged_in_ui_events": logged_in_ui,
        },
        "timeseries": timeseries,
        "endpoints": endpoints,
        "ui_views": ui_views,
        "ui_actions": ui_actions,
    }
