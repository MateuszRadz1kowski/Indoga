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
