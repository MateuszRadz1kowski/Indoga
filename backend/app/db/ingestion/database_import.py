import argparse
import os
import sys
import glob
import csv
import json
import ast
import tempfile
import psycopg2

from backend.config.db_settings import HOST, DATABASE, USER, PASSWORD

DATASET_NAME = "calebmwelsh/anilist-anime-dataset"

INSERT_SQL = """
INSERT INTO anime_data (
    id, id_mal, title_english, season_year, format, is_adult,
    genres, tags, recommendations, popularity, favourites,
    mean_score, description, episode_number, cover_image,
    trailer_id, trailer_site, season, relations, external_links, status, banner_image, creators
)
VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
ON CONFLICT (id) DO UPDATE SET
    id_mal = EXCLUDED.id_mal,
    title_english = EXCLUDED.title_english,
    season_year = EXCLUDED.season_year,
    format = EXCLUDED.format,
    is_adult = EXCLUDED.is_adult,
    mean_score = EXCLUDED.mean_score,
    popularity = EXCLUDED.popularity,
    favourites = EXCLUDED.favourites,
    status = EXCLUDED.status,
    episode_number = EXCLUDED.episode_number,
    description = EXCLUDED.description,
    cover_image = EXCLUDED.cover_image,
    trailer_id = EXCLUDED.trailer_id,
    trailer_site = EXCLUDED.trailer_site,
    season = EXCLUDED.season,
    tags = EXCLUDED.tags,
    genres = EXCLUDED.genres,
    relations = EXCLUDED.relations,
    external_links = EXCLUDED.external_links,
    banner_image = EXCLUDED.banner_image,
    creators = EXCLUDED.creators,
    recommendations = EXCLUDED.recommendations
"""


def safe_int(value):
    try:
        return int(float(str(value).strip()))
    except (ValueError, TypeError):
        return None


def safe_bool(value):
    return str(value).strip().lower() in ("true", "1", "yes")


def clean_str(value):
    val = str(value).strip()
    return val if val and val not in ("None", "NaN", "nan", "null", "") else None


def parse_raw(value):
    value = str(value).strip()
    try:
        return json.loads(value)
    except (json.JSONDecodeError, ValueError):
        pass
    try:
        return ast.literal_eval(value)
    except Exception:
        pass
    return None


def convert_tags(raw):
    parsed = parse_raw(raw)
    res = []
    if isinstance(parsed, list):
        for item in parsed:
            if isinstance(item, dict):
                res.append({"name": str(item.get("name") or ""), "rank": int(item.get("rank") or 50)})
            elif isinstance(item, str):
                res.append({"name": item, "rank": 50})
    return json.dumps(res)


def convert_genres(raw):
    parsed = parse_raw(raw)
    res = []
    if isinstance(parsed, list):
        for item in parsed:
            res.append(str(item).strip())
    return json.dumps(res)


def convert_recommendations(raw):
    parsed = parse_raw(raw)
    res = []
    if isinstance(parsed, list):
        for item in parsed:
            if not isinstance(item, dict):
                continue
            node = item.get("node") or {}
            media = node.get("mediaRecommendation") or {}
            title_dict = media.get("title") or {}
            title = title_dict.get("english") or title_dict.get("romaji") or title_dict.get("native")
            if title:
                res.append(str(title))
    return json.dumps(res)


def convert_relations(raw):
    parsed = parse_raw(raw)
    res = []
    if isinstance(parsed, list):
        for item in parsed:
            if not isinstance(item, dict):
                continue
            rel_type = item.get("relationType")
            node = item.get("node") or {}
            fmt = node.get("format")
            if rel_type and fmt:
                res.append({
                    "type": str(rel_type).upper(),
                    "format": str(fmt).upper()
                })
    return json.dumps(res)


def convert_external_links(raw):
    parsed = parse_raw(raw)
    res = []
    if isinstance(parsed, list):
        for item in parsed:
            if not isinstance(item, dict):
                continue
            url = item.get("url")
            if url:
                res.append({
                    "url": str(url),
                    "icon": str(item.get("icon") or ""),
                    "site": str(item.get("site") or ""),
                    "type": str(item.get("type") or ""),
                })
    return json.dumps(res)


def convert_creators(studios_raw, staff_raw, is_manga):
    res = []
    if is_manga:
        parsed = parse_raw(staff_raw)
        if isinstance(parsed, list):
            for item in parsed:
                if not isinstance(item, dict):
                    continue
                role = item.get("role") or "Story"
                node = item.get("node") or {}
                name_dict = node.get("name") or {}
                full_name = name_dict.get("full")
                if full_name:
                    res.append({"role": str(role), "node": {"name": {"full": str(full_name)}}})
    else:
        parsed = parse_raw(studios_raw)
        if isinstance(parsed, list):
            for item in parsed:
                if not isinstance(item, dict):
                    continue
                node = item.get("node") or {}
                name = node.get("name")
                if name:
                    res.append({"name": str(name)})
    return json.dumps(res)


def download_and_extract_dataset(temp_dir):
    from kaggle.api.kaggle_api_extended import KaggleApi

    print(f"[{DATASET_NAME}] API KAGGLE iniciation")
    api = KaggleApi()
    api.authenticate()

    print("Dowloading and upack newest set")
    api.dataset_download_files(DATASET_NAME, path=temp_dir, unzip=True)
    print("Downloading ended")


def process_and_insert(csv_file_path):
    # Windows uses a smaller C long than Linux for this API.
    field_limit = sys.maxsize
    while True:
        try:
            csv.field_size_limit(field_limit)
            break
        except OverflowError:
            field_limit //= 10

    print(f"Mapping data from : {csv_file_path}")
    packed_data = []

    with open(csv_file_path, mode='r', encoding='utf-8') as file:
        reader = csv.DictReader(file)
        required = {"id", "format", "genres", "tags"}
        missing = required - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"Dataset is missing required columns: {', '.join(sorted(missing))}")

        for row in reader:
            media_id = safe_int(row.get("id"))
            if not media_id:
                continue

            format_val = clean_str(row.get("format"))
            is_manga = format_val in ("MANGA", "NOVEL", "ONE_SHOT")

            episodes = row.get("chapters") if is_manga else row.get("episodes")

            record = (
                media_id,
                safe_int(row.get("idMal")),
                clean_str(row.get("title_english")) or clean_str(row.get("title_romaji")),
                safe_int(row.get("seasonYear")),
                format_val,
                safe_bool(row.get("isAdult")),
                convert_genres(row.get("genres")),
                convert_tags(row.get("tags")),
                convert_recommendations(row.get("recommendations")),
                safe_int(row.get("popularity")),
                safe_int(row.get("favourites")),
                safe_int(row.get("meanScore")),
                clean_str(row.get("description")),
                safe_int(episodes),
                clean_str(row.get("coverImage_extraLarge")),
                clean_str(row.get("trailer_id")),
                clean_str(row.get("trailer_site")),
                clean_str(row.get("season")),
                convert_relations(row.get("relations")),
                convert_external_links(row.get("externalLinks")),
                clean_str(row.get("status")),
                clean_str(row.get("bannerImage")),
                convert_creators(row.get("studios"), row.get("staff"), is_manga),
            )
            packed_data.append(record)

    if not packed_data:
        raise ValueError("The dataset contains no importable records.")
    print(f"Processed {len(packed_data)} records. Importing do PostgreSQL...")

    chunk_size = 2000
    config = {"host": HOST, "database": DATABASE, "user": USER, "password": PASSWORD}

    try:
        with psycopg2.connect(**config) as conn:
            with conn.cursor() as cur:
                for i in range(0, len(packed_data), chunk_size):
                    chunk = packed_data[i: i + chunk_size]
                    cur.executemany(INSERT_SQL, chunk)
                    print(f"  -> Saved: {i}–{i + len(chunk)} / {len(packed_data)}")
        print("\nSucces! Database updated.")
    except Exception as e:
        print("\n[Error DB]:", e)
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Import a compatible dataset into Indoga")
    parser.add_argument("--csv", help="Use this CSV instead of downloading the Kaggle dataset")
    args = parser.parse_args()
    if args.csv:
        process_and_insert(args.csv)
    else:
        with tempfile.TemporaryDirectory(prefix="indoga_dataset_") as temp_dir:
            download_and_extract_dataset(temp_dir)
            csv_files = glob.glob(os.path.join(temp_dir, "*.csv"))
            if len(csv_files) != 1:
                raise ValueError(f"Expected exactly one CSV file, found {len(csv_files)}; use --csv to select one")
            process_and_insert(csv_files[0])

    # Refresh only the catalog cache; user profiles remain cached.
    from backend.config.redis_client import redis_client
    try:
        redis_client.delete("anime_db:all")
    except Exception as exc:
        print(f"Warning: could not clear catalog cache: {exc}")
