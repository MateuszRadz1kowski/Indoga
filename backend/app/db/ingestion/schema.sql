CREATE TABLE IF NOT EXISTS public.anime_data (
    id integer PRIMARY KEY,
    id_mal integer,
    title_english text,
    season_year integer,
    format text,
    is_adult boolean,
    genres jsonb,
    tags jsonb,
    recommendations jsonb,
    popularity integer,
    favourites integer,
    mean_score integer,
    description text,
    episode_number integer,
    cover_image text,
    trailer_id text,
    trailer_site text,
    season text,
    relations jsonb,
    external_links jsonb,
    status text,
    banner_image text,
    creators jsonb
);

CREATE INDEX IF NOT EXISTS anime_data_title_idx ON public.anime_data (title_english);

CREATE TABLE IF NOT EXISTS public.stats_api_events (
    id BIGSERIAL PRIMARY KEY,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    endpoint TEXT NOT NULL,
    method TEXT NOT NULL,
    status_code SMALLINT NOT NULL,
    duration_ms INTEGER NOT NULL,
    is_logged_in BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE INDEX IF NOT EXISTS idx_stats_api_events_created_at_brin
    ON public.stats_api_events USING BRIN (created_at);

CREATE TABLE IF NOT EXISTS public.stats_api_hourly (
    bucket_hour TIMESTAMPTZ NOT NULL,
    endpoint TEXT NOT NULL,
    method TEXT NOT NULL,
    is_logged_in BOOLEAN NOT NULL DEFAULT FALSE,
    total_count INTEGER NOT NULL DEFAULT 0,
    status_2xx INTEGER NOT NULL DEFAULT 0,
    status_4xx INTEGER NOT NULL DEFAULT 0,
    status_5xx INTEGER NOT NULL DEFAULT 0,
    total_duration_ms BIGINT NOT NULL DEFAULT 0,
    max_duration_ms INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (bucket_hour, endpoint, method, is_logged_in)
);

CREATE INDEX IF NOT EXISTS idx_stats_api_hourly_bucket
    ON public.stats_api_hourly (bucket_hour DESC);

CREATE TABLE IF NOT EXISTS public.stats_ui_events (
    id BIGSERIAL PRIMARY KEY,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    event_type TEXT NOT NULL,
    event_name TEXT NOT NULL,
    target TEXT NOT NULL DEFAULT '',
    is_logged_in BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE INDEX IF NOT EXISTS idx_stats_ui_events_created_at_brin
    ON public.stats_ui_events USING BRIN (created_at);

CREATE TABLE IF NOT EXISTS public.stats_ui_hourly (
    bucket_hour TIMESTAMPTZ NOT NULL,
    event_type TEXT NOT NULL,
    event_name TEXT NOT NULL,
    target TEXT NOT NULL DEFAULT '',
    is_logged_in BOOLEAN NOT NULL DEFAULT FALSE,
    total_count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (bucket_hour, event_type, event_name, target, is_logged_in)
);

CREATE INDEX IF NOT EXISTS idx_stats_ui_hourly_bucket
    ON public.stats_ui_hourly (bucket_hour DESC);
