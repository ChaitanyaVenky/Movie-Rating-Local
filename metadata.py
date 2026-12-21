from concurrent.futures import ThreadPoolExecutor, as_completed
import os
import re
import sqlite3

from dotenv import load_dotenv
import httpx

from database import POSTER_DIR, get_connection, get_settings, update_movie
from scanner import _clean_title_string, _parse_clean_parent

load_dotenv()

OMDB_BASE = "https://www.omdbapi.com/"
TMDB_BASE = "https://api.themoviedb.org/3/"
TMDB_IMAGE_BASE = "https://image.tmdb.org/t/p/w500"

SERIES_META_FIELDS = [
    "status", "error_message", "imdb_id", "title", "year", "imdb_rating", "imdb_votes",
    "genres", "plot", "director", "actors", "runtime", "poster_local_path",
]

# Standard TMDb genre IDs used when falling back to TMDb search results.
TMDB_GENRES = {
    28: "Action", 12: "Adventure", 16: "Animation", 35: "Comedy", 80: "Crime",
    99: "Documentary", 18: "Drama", 10751: "Family", 14: "Fantasy", 36: "History",
    27: "Horror", 10402: "Music", 9648: "Mystery", 10749: "Romance", 878: "Sci-Fi",
    10770: "TV Movie", 53: "Thriller", 10752: "War", 37: "Western",
    10759: "Action & Adventure", 10765: "Sci-Fi & Fantasy",
}


def _na(value):
    """OMDb sends the string 'N/A' for missing values — map it (and empties) to None."""
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.upper() == "N/A":
        return None
    return text


def _to_int(value):
    text = _na(value)
    if text is None:
        return None
    match = re.search(r"-?\d+", text.replace(",", ""))
    return int(match.group()) if match else None


def _to_float(value):
    text = _na(value)
    if text is None:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def map_omdb_response(data: dict) -> dict:
    matched = str(data.get("Response") or "") == "True"
    return {
        "matched": matched,
        "title": _na(data.get("Title")),
        "year": _to_int(data.get("Year")),
        "imdb_id": _na(data.get("imdbID")),
        "imdb_rating": _to_float(data.get("imdbRating")),
        "imdb_votes": _to_int(data.get("imdbVotes")),
        "genres": _na(data.get("Genre")),
        "plot": _na(data.get("Plot")),
        "director": _na(data.get("Director")),
        "actors": _na(data.get("Actors")),
        "runtime": _to_int(data.get("Runtime")),
        "poster": _na(data.get("Poster")),
        "local_poster_path": None,
    }


def _get_api_keys() -> dict:
    settings = get_settings()
    return {
        "omdb": (settings.get("omdb") or "").strip() or os.getenv("OMDB_API_KEY", "").strip(),
        "tmdb": (settings.get("tmdb") or "").strip() or os.getenv("TMDB_API_KEY", "").strip(),
    }


def tmdb_auth_kwargs(api_key: str) -> tuple[dict, dict]:
    """Support both TMDb v4 JWT Bearer tokens and v3 api_key strings."""
    token = (api_key or "").strip()
    if token.startswith("eyJ") or token.count(".") == 2:
        return {"Authorization": f"Bearer {token}"}, {}
    return {}, {"api_key": token}


def _is_valid_image(data: bytes) -> bool:
    if not data or len(data) < 500:
        return False
    return (
        data.startswith(b"\xff\xd8")
        or data.startswith(b"\x89PNG")
        or (data.startswith(b"RIFF") and b"WEBP" in data[:16])
    )


def _download_poster(url: str, poster_id: str, client: httpx.Client | None = None) -> str | None:
    POSTER_DIR.mkdir(parents=True, exist_ok=True)
    path = POSTER_DIR / f"{poster_id}.jpg"
    if path.is_file() and path.stat().st_size > 500:
        return str(path)
    getter = client.get if client is not None else httpx.get
    response = getter(url, timeout=15.0, follow_redirects=True)
    response.raise_for_status()
    if not _is_valid_image(response.content):
        return None
    path.write_bytes(response.content)
    return str(path)


def _tmdb_get(endpoint: str, api_key: str, params: dict | None = None, client: httpx.Client | None = None) -> dict:
    headers, auth_params = tmdb_auth_kwargs(api_key)
    merged_params = {**auth_params, **(params or {})}
    getter = client.get if client is not None else httpx.get
    response = getter(f"{TMDB_BASE}{endpoint}", params=merged_params, headers=headers, timeout=15.0)
    response.raise_for_status()
    return response.json()


def _tmdb_find_by_imdb(imdb_id: str, media_type: str, api_key: str, client: httpx.Client | None = None) -> dict | None:
    data = _tmdb_get(f"find/{imdb_id}", api_key, {"external_source": "imdb_id"}, client=client)
    results = data.get("tv_results" if media_type == "tv" else "movie_results") or []
    if not results:
        results = data.get("movie_results") or data.get("tv_results") or []
    return results[0] if results else None


def _tmdb_search(title: str, year, media_type: str, api_key: str, client: httpx.Client | None = None) -> dict | None:
    endpoint = "search/tv" if media_type == "tv" else "search/movie"
    params: dict = {"query": title}
    if year:
        params["first_air_date_year" if media_type == "tv" else "year"] = year
    data = _tmdb_get(endpoint, api_key, params, client=client)
    results = data.get("results") or []
    if not results and year:
        # Retry without year in case local folder year differs from release year.
        data = _tmdb_get(endpoint, api_key, {"query": title}, client=client)
        results = data.get("results") or []
    if not results:
        return None
    hit = results[0]
    tmdb_id = hit.get("id")
    imdb_id = None
    if tmdb_id:
        try:
            ext_ep = f"tv/{tmdb_id}/external_ids" if media_type == "tv" else f"movie/{tmdb_id}/external_ids"
            ext = _tmdb_get(ext_ep, api_key, client=client)
            imdb_id = _na(ext.get("imdb_id"))
        except Exception:
            pass
    genre_names = [TMDB_GENRES[gid] for gid in (hit.get("genre_ids") or []) if gid in TMDB_GENRES]
    date_str = hit.get("first_air_date") if media_type == "tv" else hit.get("release_date")
    return {
        "tmdb_id": tmdb_id,
        "imdb_id": imdb_id,
        "title": _na(hit.get("name") if media_type == "tv" else hit.get("title")),
        "year": _to_int((date_str or "")[:4]),
        "plot": _na(hit.get("overview")),
        "genres": ", ".join(genre_names) or None,
        "poster_path": _na(hit.get("poster_path")),
    }


def _fetch_poster(
    poster_id: str,
    omdb_data: dict,
    keys: dict,
    media_type: str = "movie",
    tmdb_poster_path: str | None = None,
    imdb_id: str | None = None,
    client: httpx.Client | None = None,
) -> str | None:
    # 1. Direct TMDb poster path if already discovered during search/find.
    if tmdb_poster_path:
        try:
            if _download_poster(f"{TMDB_IMAGE_BASE}{tmdb_poster_path}", poster_id, client=client):
                return str(poster_id)
        except Exception:
            pass

    # 2. TMDb /find by IMDb ID (high-res posters).
    if keys.get("tmdb") and imdb_id:
        try:
            found = _tmdb_find_by_imdb(str(imdb_id), media_type, keys["tmdb"], client=client)
            p_path = _na(found.get("poster_path")) if found else None
            if p_path and _download_poster(f"{TMDB_IMAGE_BASE}{p_path}", poster_id, client=client):
                return str(poster_id)
        except Exception:
            pass

    # 3. Fallback to OMDb poster URL (supports both mapped 'poster' and raw 'Poster').
    poster_url = _na(omdb_data.get("poster") or omdb_data.get("Poster"))
    if poster_url:
        try:
            if _download_poster(poster_url, poster_id, client=client):
                return str(poster_id)
        except Exception:
            return None
    return None


def get_pending_movies() -> list:
    conn = get_connection()
    conn.row_factory = sqlite3.Row
    rows = conn.execute("SELECT * FROM movies WHERE status IN ('unmatched', 'error') ORDER BY id ASC").fetchall()
    movies = [dict(r) for r in rows]
    conn.close()
    return movies


def _poster_file_exists(poster_id: str | None) -> bool:
    if not poster_id:
        return False
    path = POSTER_DIR / f"{poster_id}.jpg"
    return path.is_file() and path.stat().st_size > 500


def missing_metadata_rows(movies: list) -> list:
    """Rows that failed, were never matched, or are missing poster/plot/rating."""
    out = []
    for m in movies:
        if m.get("status") in ("unmatched", "error"):
            out.append(m)
        elif m.get("status") == "matched" and (
            not m.get("poster_local_path")
            or not m.get("plot")
            or m.get("imdb_rating") is None
        ):
            out.append(m)
    return out


def missing_metadata_rows_on_disk(movies: list) -> list:
    """Like missing_metadata_rows, also catching rows whose cached poster file is absent."""
    out = []
    for m in movies:
        if m.get("status") in ("unmatched", "error"):
            out.append(m)
        elif m.get("status") == "matched" and (
            not _poster_file_exists(m.get("poster_local_path"))
            or not m.get("plot")
            or m.get("imdb_rating") is None
        ):
            out.append(m)
    return out


def _omdb_params(title, year, media_type, keys, imdb_id=None) -> dict:
    params = {"apikey": keys["omdb"], "plot": "short"}
    if imdb_id:
        params["i"] = imdb_id
    else:
        params["t"] = title
        if year:
            params["y"] = year
        if media_type == "tv":
            params["type"] = "series"
    return params


def _query_omdb(params: dict, client: httpx.Client | None = None) -> dict:
    getter = client.get if client is not None else httpx.get
    response = getter(OMDB_BASE, params=params, timeout=20.0)
    response.raise_for_status()
    return response.json()


def match_movie(row: dict, client: httpx.Client | None = None) -> dict:
    keys = _get_api_keys()
    if not keys.get("omdb") and not keys.get("tmdb"):
        msg = "Missing OMDb/TMDb API key"
        update_movie(row["id"], {"status": "error", "error_message": msg})
        return {"id": row["id"], "status": "error", "error_message": msg}

    media_type = row.get("media_type") or "movie"
    title = row.get("parsed_title") or row.get("title")
    year = row.get("parsed_year") or row.get("year")
    explicit_imdb = _na(row.get("imdb_id"))

    if not title and not explicit_imdb:
        message = "Could not parse a title from the filename"
        update_movie(row["id"], {"status": "unmatched", "error_message": message})
        return {"id": row["id"], "status": "unmatched", "error_message": message}

    mapped = {"matched": False}
    tmdb_hit = None
    omdb_error = None

    # 1. Try OMDb directly (by IMDb ID if known, otherwise title + year, then title only,
    #    then cleaned title / parent-folder title fallbacks).
    if keys.get("omdb"):
        candidates: list[tuple[str | None, int | None]] = []
        if not explicit_imdb:
            candidates.append((title, year))
            if year:
                candidates.append((title, None))
            cleaned = _clean_title_string(title)
            if cleaned and cleaned.lower() != (title or "").lower():
                candidates.append((cleaned, year))
                if year:
                    candidates.append((cleaned, None))
            file_path = row.get("file_path") or ""
            if file_path:
                parent_dir = os.path.basename(os.path.dirname(file_path))
                p_title, p_year = _parse_clean_parent(parent_dir)
                if p_title and p_title.lower() != (title or "").lower():
                    candidates.append((p_title, p_year or year))
                    candidates.append((p_title, None))
        seen_c: set[tuple[str, int | None]] = set()
        try:
            if explicit_imdb:
                data = _query_omdb(_omdb_params(title, year, media_type, keys, imdb_id=explicit_imdb), client=client)
                mapped = map_omdb_response(data)
            else:
                for cand_title, cand_year in candidates:
                    if not cand_title:
                        continue
                    ck = (cand_title.lower(), cand_year)
                    if ck in seen_c:
                        continue
                    seen_c.add(ck)
                    data = _query_omdb(_omdb_params(cand_title, cand_year, media_type, keys), client=client)
                    mapped = map_omdb_response(data)
                    if mapped["matched"]:
                        break
        except Exception as exc:  # noqa: BLE001
            if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 401:
                msg = "OMDb daily limit reached or key rejected"
                update_movie(row["id"], {"status": "error", "error_message": msg})
                return {"id": row["id"], "status": "error", "error_message": msg, "auth_failed": True}
            omdb_error = f"OMDb request failed: {exc}"

    # 2. If OMDb missed (e.g. missing punctuation/apostrophe or regional release),
    #    use TMDb fuzzy search to resolve the IMDb ID, then fetch official IMDb rating from OMDb.
    if not mapped.get("matched") and keys.get("tmdb") and title:
        try:
            tmdb_hit = _tmdb_search(title, year, media_type, keys["tmdb"], client=client)
        except Exception:
            tmdb_hit = None

        if tmdb_hit and tmdb_hit.get("imdb_id") and keys.get("omdb") and not omdb_error:
            try:
                data = _query_omdb(
                    _omdb_params(title, year, media_type, keys, imdb_id=tmdb_hit["imdb_id"]),
                    client=client,
                )
                mapped = map_omdb_response(data)
            except Exception as exc:  # noqa: BLE001
                if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 401:
                    msg = "OMDb daily limit reached or key rejected"
                    update_movie(row["id"], {"status": "error", "error_message": msg})
                    return {"id": row["id"], "status": "error", "error_message": msg, "auth_failed": True}
                omdb_error = f"OMDb request failed: {exc}"

    # If neither OMDb nor TMDb matched:
    if not mapped.get("matched") and not tmdb_hit:
        if omdb_error:
            update_movie(row["id"], {"status": "error", "error_message": omdb_error})
            return {"id": row["id"], "status": "error", "error_message": omdb_error}
        error_message = f"No movie found for '{title}' ({year})" if year else f"No movie found for '{title}'"
        update_movie(row["id"], {"status": "unmatched", "error_message": error_message})
        return {"id": row["id"], "status": "unmatched", "error_message": error_message}

    # Merge OMDb (preferred for IMDb rating) + TMDb (fallback for missing plot/genres/poster).
    imdb_id = mapped.get("imdb_id") or (tmdb_hit.get("imdb_id") if tmdb_hit else None)
    tmdb_poster_path = tmdb_hit.get("poster_path") if tmdb_hit else None
    final_title = mapped.get("title") or (tmdb_hit.get("title") if tmdb_hit else None) or title
    final_year = mapped.get("year") or (tmdb_hit.get("year") if tmdb_hit else None) or year
    final_genres = mapped.get("genres") or (tmdb_hit.get("genres") if tmdb_hit else None)
    final_plot = mapped.get("plot") or (tmdb_hit.get("plot") if tmdb_hit else None)

    # Fill missing plot from TMDb /find if OMDb matched without a synopsis.
    if (not final_plot or not tmdb_poster_path) and imdb_id and keys.get("tmdb") and not tmdb_hit:
        try:
            found = _tmdb_find_by_imdb(str(imdb_id), media_type, keys["tmdb"], client=client)
            if found:
                if not tmdb_poster_path:
                    tmdb_poster_path = _na(found.get("poster_path"))
                if not final_plot:
                    final_plot = _na(found.get("overview"))
                if not final_genres:
                    g_names = [TMDB_GENRES[g] for g in (found.get("genre_ids") or []) if g in TMDB_GENRES]
                    final_genres = ", ".join(g_names) or None
        except Exception:
            pass

    poster_id = imdb_id or (f"tmdb_{tmdb_hit['tmdb_id']}" if tmdb_hit and tmdb_hit.get("tmdb_id") else None)
    local_poster = None
    if poster_id:
        local_poster = _fetch_poster(
            str(poster_id),
            mapped,
            keys,
            media_type=media_type,
            tmdb_poster_path=tmdb_poster_path,
            imdb_id=imdb_id,
            client=client,
        )

    update_movie(
        row["id"],
        {
            "status": "matched",
            "error_message": None,
            "imdb_id": imdb_id,
            "title": final_title,
            "year": final_year,
            "imdb_rating": mapped.get("imdb_rating"),
            "imdb_votes": mapped.get("imdb_votes"),
            "genres": final_genres,
            "plot": final_plot,
            "director": mapped.get("director"),
            "actors": mapped.get("actors"),
            "runtime": mapped.get("runtime"),
            "poster_local_path": local_poster,
        },
    )
    return {"id": row["id"], "status": "matched"}


def _propagate_series(series_key: str, source_id: int):
    """Copy series-level metadata from one matched episode row to its siblings."""
    conn = get_connection()
    conn.row_factory = sqlite3.Row
    source = conn.execute("SELECT * FROM movies WHERE id = ?", (source_id,)).fetchone()
    if source is None:
        conn.close()
        return
    payload = {field: source[field] for field in SERIES_META_FIELDS}
    assignments = ", ".join(f"{field} = ?" for field in SERIES_META_FIELDS)
    conn.execute(
        f"UPDATE movies SET {assignments} WHERE media_type = 'tv' AND series_key = ? AND id != ?",
        (*payload.values(), series_key, source_id),
    )
    conn.commit()
    conn.close()


def match_all(rows: list, on_progress=None, max_workers: int = 6) -> dict:
    """Match a batch of rows concurrently; TV episodes sharing a series_key are looked up once."""
    stats = {"matched": 0, "unmatched": 0, "error": 0, "stopped_reason": None}
    if not rows:
        return stats

    # Group TV siblings so each series is fetched only once.
    primary_rows = []
    series_siblings: dict[str, list[dict]] = {}
    seen_series: set[str] = set()
    for row in rows:
        series_key = row.get("series_key") if row.get("media_type") == "tv" else None
        if series_key:
            if series_key in seen_series:
                series_siblings.setdefault(series_key, []).append(row)
                continue
            seen_series.add(series_key)
        primary_rows.append(row)

    total = len(rows)
    completed = 0

    with httpx.Client(follow_redirects=True) as client:
        with ThreadPoolExecutor(max_workers=max(1, min(max_workers, len(primary_rows)))) as pool:
            future_map = {pool.submit(match_movie, row, client): row for row in primary_rows}
            for future in as_completed(future_map):
                row = future_map[future]
                try:
                    result = future.result()
                except Exception as exc:  # noqa: BLE001
                    result = {"id": row["id"], "status": "error", "error_message": str(exc)}
                status = result["status"]
                stats[status] = stats.get(status, 0) + 1
                completed += 1
                if on_progress:
                    on_progress(completed, total, row.get("parsed_title") or row.get("file_name") or "")

                if result.get("auth_failed"):
                    stats["stopped_reason"] = result.get("error_message") or "OMDb daily limit reached or key rejected"
                    for pending in future_map:
                        if not pending.done():
                            pending.cancel()
                    break

                series_key = row.get("series_key") if row.get("media_type") == "tv" else None
                if series_key and series_key in series_siblings:
                    _propagate_series(series_key, row["id"])
                    for sib in series_siblings[series_key]:
                        stats[status] = stats.get(status, 0) + 1
                        completed += 1
                        if on_progress:
                            on_progress(completed, total, sib.get("parsed_title") or sib.get("file_name") or "")

    return stats
