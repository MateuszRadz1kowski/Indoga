import queue
import re
import threading
import time
from datetime import datetime, timezone
from typing import Dict, List, Tuple

from psycopg2.extras import execute_values

from backend.app.db.threaded_connection_pool import get_db_connection

_BOT_UA_PATTERN = re.compile(
    r"(bot|crawl|spider|slurp|bingpreview|facebookexternalhit|twitterbot|discordbot|"
    r"whatsapp|telegrambot|linkedinbot|headless|lighthouse|pagespeed|curl/|wget/|"
    r"python-requests|python-urllib|httpx|aiohttp|go-http-client|java/|okhttp|"
    r"uptime|pingdom|datadog|ahrefs|semrush|mj12bot|yandex|baiduspider|"
    r"duckduckbot|applebot|petalbot|bytespider|gptbot|claudebot|anthropic|"
    r"censys|shodan|zgrab|nmap|masscan|nuclei|sqlmap)",
    re.IGNORECASE,
)


def is_bot_user_agent(user_agent: str | None) -> bool:
    """Return True when the User-Agent looks like an automated crawler or script."""
    if not user_agent or not user_agent.strip():
        return True
    return bool(_BOT_UA_PATTERN.search(user_agent))


def _truncate_to_hour(dt: datetime) -> datetime:
    return dt.replace(minute=0, second=0, microsecond=0)


class StatsCollector:
    """Non-blocking, threaded batch writer for anonymous API and UI usage stats."""

    def __init__(self, max_queue_size: int = 5000, batch_size: int = 100, flush_interval: float = 2.0):
        self._queue: queue.Queue = queue.Queue(maxsize=max_queue_size)
        self._batch_size = batch_size
        self._flush_interval = flush_interval
        self._stop_event = threading.Event()
        self._worker: threading.Thread | None = None

    def start(self) -> None:
        if self._worker is not None and self._worker.is_alive():
            return
        self._stop_event.clear()
        self._worker = threading.Thread(
            target=self._run_loop,
            name="indoga-stats-writer",
            daemon=True,
        )
        self._worker.start()

    def stop(self, timeout: float = 3.0) -> None:
        self._stop_event.set()
        if self._worker is not None and self._worker.is_alive():
            self._worker.join(timeout=timeout)

    def enqueue_api_event(
        self,
        endpoint: str,
        method: str,
        status_code: int,
        duration_ms: int,
        is_logged_in: bool,
    ) -> None:
        try:
            self._queue.put_nowait(
                (
                    "api",
                    datetime.now(timezone.utc),
                    endpoint[:128],
                    method[:16],
                    int(status_code),
                    max(0, int(duration_ms)),
                    bool(is_logged_in),
                )
            )
        except queue.Full:
            pass

    def enqueue_ui_event(
        self,
        event_type: str,
        event_name: str,
        target: str,
        is_logged_in: bool,
    ) -> None:
        try:
            self._queue.put_nowait(
                (
                    "ui",
                    datetime.now(timezone.utc),
                    event_type[:32],
                    event_name[:64],
                    (target or "")[:64],
                    bool(is_logged_in),
                )
            )
        except queue.Full:
            pass

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            batch = self._collect_batch()
            if batch:
                self._flush_batch(batch)
            else:
                self._stop_event.wait(self._flush_interval)

        # Drain remaining items on shutdown
        remaining = self._collect_batch(max_items=self._queue.qsize())
        if remaining:
            self._flush_batch(remaining)

    def _collect_batch(self, max_items: int | None = None) -> List[Tuple]:
        limit = max_items if max_items is not None else self._batch_size
        batch: List[Tuple] = []
        deadline = time.monotonic() + self._flush_interval

        while len(batch) < limit:
            remaining_time = deadline - time.monotonic()
            if remaining_time <= 0 and batch:
                break
            try:
                timeout = min(0.5, max(0.05, remaining_time)) if not batch else 0.01
                item = self._queue.get(timeout=timeout)
                batch.append(item)
            except queue.Empty:
                if batch or self._stop_event.is_set() or remaining_time <= 0:
                    break
        return batch

    def _flush_batch(self, batch: List[Tuple]) -> None:
        api_rows = []
        api_agg: Dict[Tuple[datetime, str, str, bool], List[int]] = {}
        ui_rows = []
        ui_agg: Dict[Tuple[datetime, str, str, str, bool], int] = {}

        for item in batch:
            kind = item[0]
            if kind == "api":
                _, ts, endpoint, method, status_code, duration_ms, is_logged_in = item
                api_rows.append((ts, endpoint, method, status_code, duration_ms, is_logged_in))

                key = (_truncate_to_hour(ts), endpoint, method, is_logged_in)
                acc = api_agg.get(key)
                if acc is None:
                    acc = [0, 0, 0, 0, 0, 0]  # total, 2xx, 4xx, 5xx, sum_dur, max_dur
                    api_agg[key] = acc
                acc[0] += 1
                if 200 <= status_code < 300:
                    acc[1] += 1
                elif 400 <= status_code < 500:
                    acc[2] += 1
                elif status_code >= 500:
                    acc[3] += 1
                acc[4] += duration_ms
                if duration_ms > acc[5]:
                    acc[5] = duration_ms
            elif kind == "ui":
                _, ts, event_type, event_name, target, is_logged_in = item
                ui_rows.append((ts, event_type, event_name, target, is_logged_in))
                ukey = (_truncate_to_hour(ts), event_type, event_name, target, is_logged_in)
                ui_agg[ukey] = ui_agg.get(ukey, 0) + 1

        try:
            with get_db_connection() as conn:
                with conn.cursor() as cur:
                    if api_rows:
                        execute_values(
                            cur,
                            """
                            INSERT INTO public.stats_api_events
                                (created_at, endpoint, method, status_code, duration_ms, is_logged_in)
                            VALUES %s
                            """,
                            api_rows,
                        )
                        api_agg_rows = [
                            (k[0], k[1], k[2], k[3], v[0], v[1], v[2], v[3], v[4], v[5])
                            for k, v in api_agg.items()
                        ]
                        execute_values(
                            cur,
                            """
                            INSERT INTO public.stats_api_hourly
                                (bucket_hour, endpoint, method, is_logged_in,
                                 total_count, status_2xx, status_4xx, status_5xx,
                                 total_duration_ms, max_duration_ms)
                            VALUES %s
                            ON CONFLICT (bucket_hour, endpoint, method, is_logged_in)
                            DO UPDATE SET
                                total_count = public.stats_api_hourly.total_count + EXCLUDED.total_count,
                                status_2xx = public.stats_api_hourly.status_2xx + EXCLUDED.status_2xx,
                                status_4xx = public.stats_api_hourly.status_4xx + EXCLUDED.status_4xx,
                                status_5xx = public.stats_api_hourly.status_5xx + EXCLUDED.status_5xx,
                                total_duration_ms = public.stats_api_hourly.total_duration_ms + EXCLUDED.total_duration_ms,
                                max_duration_ms = GREATEST(public.stats_api_hourly.max_duration_ms, EXCLUDED.max_duration_ms)
                            """,
                            api_agg_rows,
                        )

                    if ui_rows:
                        execute_values(
                            cur,
                            """
                            INSERT INTO public.stats_ui_events
                                (created_at, event_type, event_name, target, is_logged_in)
                            VALUES %s
                            """,
                            ui_rows,
                        )
                        ui_agg_rows = [
                            (k[0], k[1], k[2], k[3], k[4], count)
                            for k, count in ui_agg.items()
                        ]
                        execute_values(
                            cur,
                            """
                            INSERT INTO public.stats_ui_hourly
                                (bucket_hour, event_type, event_name, target, is_logged_in, total_count)
                            VALUES %s
                            ON CONFLICT (bucket_hour, event_type, event_name, target, is_logged_in)
                            DO UPDATE SET
                                total_count = public.stats_ui_hourly.total_count + EXCLUDED.total_count
                            """,
                            ui_agg_rows,
                        )
                conn.commit()
        except Exception as exc:
            print(f"[STATS] Warning: failed to flush stats batch: {exc}")


stats_collector = StatsCollector()
