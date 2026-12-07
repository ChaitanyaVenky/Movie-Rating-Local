import math
import os

from dotenv import load_dotenv
import streamlit as st

from actions import copy_to_clipboard, open_folder_in_explorer, pick_folder
from database import (
    POSTER_DIR,
    get_movie,
    get_movies,
    get_settings,
    init_db,
    prune_missing_in_folder,
    set_settings,
    update_movie,
    upsert_movie,
)
from metadata import (
    _get_api_keys,
    match_all,
    match_movie,
    missing_metadata_rows_on_disk,
)
from scanner import build_cards, discover_video_files, normalize_path

load_dotenv()

st.set_page_config(
    page_title="Local movie picker",
    page_icon=":material/movie:",
    layout="wide",
)

init_db()

CARDS_PER_PAGE = 24


# ---------------------------------------------------------------- helpers

def rating_value(movie: dict) -> float:
    """Sort/filter key — unrated items sort last."""
    rating = movie.get("imdb_rating")
    return float(rating) if isinstance(rating, (int, float)) else 0.0


def display_title(movie: dict) -> str:
    return movie.get("title") or movie.get("parsed_title") or "Unknown title"


def display_year(movie: dict):
    return movie.get("year") or movie.get("parsed_year")


def poster_path(movie: dict):
    poster_id = movie.get("poster_local_path")
    if poster_id:
        path = POSTER_DIR / f"{poster_id}.jpg"
        if path.is_file() and path.stat().st_size > 500:
            return path
    return None


def short_synopsis(plot: str | None, limit: int = 150) -> str:
    text = (plot or "").strip()
    if not text:
        return "No synopsis available yet."
    if len(text) <= limit:
        return text
    trimmed = text[:limit].rsplit(" ", 1)[0].rstrip(".,;:")
    return f"{trimmed}…"


def format_genres(genres: str | None) -> str:
    parts = [g.strip() for g in (genres or "").split(",") if g.strip()]
    return " · ".join(parts) if parts else "Genre unavailable"


@st.cache_data(ttl=10)
def load_movies(folder_path: str | None = None) -> list:
    return get_movies(folder_path=folder_path)


def _rating_badge(movie: dict):
    rating = movie.get("imdb_rating")
    if isinstance(rating, (int, float)):
        st.badge(f"{rating:.1f} IMDb", icon=":material/star:", color="yellow")
    else:
        st.badge("Unrated", color="gray")


# ---------------------------------------------------------------- dialogs

@st.dialog("API keys")
def open_settings():
    keys = _get_api_keys()
    omdb = st.text_input("OMDb API key", value=keys.get("omdb") or "", key="omdb_key_input")
    tmdb = st.text_input(
        "TMDb API key or read access token",
        value=keys.get("tmdb") or "",
        key="tmdb_key_input",
    )
    if st.button("Save keys", type="primary", icon=":material/save:", key="save_keys_btn"):
        set_settings("omdb", omdb.strip())
        set_settings("tmdb", tmdb.strip())
        st.cache_data.clear()
        st.toast("API keys saved")
        st.rerun()


@st.dialog("Movie details", width="large")
def show_details(movie_id: int):
    movie = get_movie(movie_id)
    if not movie:
        st.error("Movie not found.")
        return

    poster_col, info_col = st.columns([1, 2], gap="medium")
    with poster_col:
        path = poster_path(movie)
        if path:
            st.image(str(path), width="stretch", alt=f"{display_title(movie)} poster")
        else:
            st.caption(":material/movie: Poster unavailable")

    with info_col:
        year = display_year(movie)
        heading = f"{display_title(movie)} ({year})" if year else display_title(movie)
        st.markdown(f"### {heading}")

        with st.container(horizontal=True):
            _rating_badge(movie)
            if movie.get("runtime"):
                st.badge(f"{movie['runtime']} min", icon=":material/schedule:", color="gray")

        st.caption(format_genres(movie.get("genres")))

        if movie.get("plot"):
            st.write(movie["plot"])
        else:
            st.caption("No synopsis available.")

        if movie.get("director"):
            st.caption(f"Director: {movie['director']}")
        if movie.get("actors"):
            st.caption(f"Cast: {movie['actors']}")
        st.caption(f"Location: {movie.get('file_path')}")

        with st.container(horizontal=True):
            if st.button("Open folder", type="primary", icon=":material/folder_open:", key="detail_open_btn"):
                open_folder_in_explorer(movie.get("file_path") or "")
                st.toast("Opened in Explorer")
            if st.button("Copy path", icon=":material/content_copy:", key="detail_copy_path_btn"):
                copy_to_clipboard(movie.get("file_path") or "")
                st.toast("Path copied")

    with st.expander("Fix wrong match", icon=":material/edit:"):
        fix_title = st.text_input("Title", value=movie.get("parsed_title") or "", key="fix_title_input")
        fix_year = st.text_input("Year", value=str(movie.get("parsed_year") or ""), key="fix_year_input")
        fix_imdb = st.text_input("IMDb ID (optional, e.g. tt0172495)", value=movie.get("imdb_id") or "", key="fix_imdb_input")
        if st.button("Re-match", icon=":material/refresh:", key="fix_match_btn"):
            year_val = int(fix_year.strip()) if fix_year.strip().isdigit() else None
            update_movie(
                movie_id,
                {
                    "parsed_title": fix_title.strip(),
                    "parsed_year": year_val,
                    "imdb_id": fix_imdb.strip() or None,
                    "status": "unmatched",
                    "error_message": None,
                },
            )
            with st.spinner("Fetching updated movie info…"):
                refreshed = get_movie(movie_id)
                if refreshed:
                    match_movie(refreshed)
            st.cache_data.clear()
            st.rerun()


@st.dialog("Series details", width="large")
def show_series_details(series_key: str, active_folder: str | None):
    eps = [m for m in load_movies(active_folder) if m.get("series_key") == series_key]
    if not eps:
        st.error("Series not found.")
        return
    matched = [e for e in eps if e.get("title")]
    rep = matched[0] if matched else eps[0]

    poster_col, info_col = st.columns([1, 2], gap="medium")
    with poster_col:
        path = poster_path(rep) or next((poster_path(e) for e in eps if poster_path(e)), None)
        if path:
            st.image(str(path), width="stretch", alt=f"{display_title(rep)} poster")
        else:
            st.caption(":material/tv: Poster unavailable")

    with info_col:
        year = display_year(rep)
        heading = f"{display_title(rep)} ({year})" if year else display_title(rep)
        st.markdown(f"### {heading}")
        seasons = len({e.get("season") for e in eps if e.get("season") is not None}) or 1
        with st.container(horizontal=True):
            _rating_badge(rep)
            st.badge(f"{seasons} season{'s' if seasons != 1 else ''} · {len(eps)} episodes", color="gray")
        st.caption(format_genres(rep.get("genres")))
        if rep.get("plot"):
            st.write(rep["plot"])
        if st.button("Open folder", type="primary", icon=":material/folder_open:", key="series_open_btn"):
            open_folder_in_explorer(rep.get("file_path") or "")
            st.toast("Opened in Explorer")


# ---------------------------------------------------------------- scanning

def run_scan(folder: str, status_container=None):
    norm_folder = normalize_path(folder)
    candidates = discover_video_files(norm_folder)
    total = len(candidates)
    if total == 0:
        st.session_state["scan_msg"] = ("warn", "No movie files found in that folder (minimum 50 MB).")
        return

    host = status_container or st.sidebar
    scan_bar = host.progress(0.0, text=f"Scanning folder… 0/{total}")
    found_paths: set[str] = set()
    for index, candidate in enumerate(candidates):
        found_paths.add(candidate["file_path"])
        upsert_movie(
            candidate["file_path"],
            candidate["file_name"],
            candidate["file_size_bytes"],
            candidate["parsed_title"],
            candidate["parsed_year"],
            media_type=candidate["media_type"],
            series_key=candidate["series_key"],
            season=candidate["season"],
            episode=candidate["episode"],
            resolution=candidate["resolution"],
        )
        if (index + 1) % 10 == 0 or index + 1 == total:
            scan_bar.progress((index + 1) / total, text=f"Scanning folder… {index + 1}/{total}")

    removed = prune_missing_in_folder(norm_folder, found_paths)
    set_settings("last_folder", norm_folder)
    scan_bar.empty()

    folder_movies = get_movies(folder_path=norm_folder)
    to_fetch = missing_metadata_rows_on_disk(folder_movies)
    if to_fetch:
        fetch_bar = host.progress(0.0, text=f"Fetching posters & ratings… 0/{len(to_fetch)}")

        def on_progress(done, count, name):
            fetch_bar.progress(done / count, text=f"Fetching posters & ratings… {done}/{count} — {name}")

        stats = match_all(to_fetch, on_progress=on_progress)
        fetch_bar.empty()
        summary = f"Found {total} movies · fetched {stats['matched']} details"
        if removed:
            summary += f" · removed {removed} deleted"
    else:
        summary = f"Found {total} movies — all posters & ratings are up to date"
        if removed:
            summary += f" ({removed} deleted removed)"

    st.session_state["scan_msg"] = ("success", summary)
    st.cache_data.clear()


def fetch_missing(movies: list):
    rows = missing_metadata_rows_on_disk(movies)
    if not rows:
        st.toast("All posters and ratings are already fetched")
        return
    bar = st.sidebar.progress(0.0, text=f"Fetching posters & ratings… 0/{len(rows)}")

    def on_progress(done, count, name):
        bar.progress(done / count, text=f"Fetching posters & ratings… {done}/{count} — {name}")

    stats = match_all(rows, on_progress=on_progress)
    bar.empty()
    st.session_state["scan_msg"] = (
        "success",
        f"Updated {stats['matched']} movies ({stats['unmatched']} unmatched, {stats['error']} errors).",
    )
    st.cache_data.clear()


# ---------------------------------------------------------------- state & data

settings = get_settings()
active_folder = settings.get("last_folder") or None
all_movies = load_movies(active_folder)
if not all_movies and active_folder:
    # Fall back to all indexed rows if last_folder was changed/empty.
    all_movies = load_movies(None)
    if all_movies:
        active_folder = None


# ---------------------------------------------------------------- welcome state

if not all_movies:
    _left, center, _right = st.columns([1, 2, 1])
    with center:
        st.space("large")
        with st.container(border=True):
            st.title("Local movie picker", icon=":material/movie:", anchor=False)
            st.caption(
                "Give the path to your local movies folder to see posters, IMDb ratings, "
                "genres, and synopses — sorted by the best movies to watch next."
            )

            def _welcome_browse():
                picked = pick_folder()
                if picked:
                    st.session_state["welcome_folder_input"] = picked

            welcome_folder = st.text_input(
                "Movies folder path",
                placeholder=r"E:\Movies",
                value=settings.get("last_folder", ""),
                key="welcome_folder_input",
            )
            c1, c2 = st.columns(2)
            with c1:
                st.button(
                    "Browse folder",
                    icon=":material/folder_open:",
                    width="stretch",
                    key="welcome_pick_btn",
                    on_click=_welcome_browse,
                )
            with c2:
                scan_now = st.button(
                    "Scan folder",
                    type="primary",
                    icon=":material/search:",
                    width="stretch",
                    key="welcome_scan_btn",
                )

            if scan_now:
                target = (welcome_folder or "").strip()
                if target and os.path.isdir(target):
                    run_scan(target, status_container=center)
                    st.rerun()
                else:
                    st.error("Enter a valid folder path on this PC.")

            keys = _get_api_keys()
            if not keys.get("omdb") and not keys.get("tmdb"):
                st.warning("Add your OMDb or TMDb API key to fetch posters and IMDb ratings.")
                if st.button("Configure API keys", icon=":material/key:", width="stretch", key="welcome_settings_btn"):
                    open_settings()

        scan_msg = st.session_state.pop("scan_msg", None)
        if scan_msg:
            kind, text = scan_msg
            (st.success if kind == "success" else st.warning)(text)
    st.stop()


# ---------------------------------------------------------------- sidebar

with st.sidebar:
    st.header("Movie folder", icon=":material/folder:")

    def _browse_clicked():
        picked = pick_folder()
        if picked:
            st.session_state["folder_input"] = picked

    folder = st.text_input(
        "Folder path",
        placeholder=r"E:\Movies",
        value=settings.get("last_folder", ""),
        label_visibility="collapsed",
        key="folder_input",
    )
    b_col, s_col = st.columns(2)
    with b_col:
        st.button(
            "Browse",
            icon=":material/folder_open:",
            width="stretch",
            key="browse_btn",
            on_click=_browse_clicked,
        )
    with s_col:
        scan_clicked = st.button(
            "Scan",
            type="primary",
            icon=":material/search:",
            width="stretch",
            key="scan_btn",
        )

    if scan_clicked:
        target = (folder or "").strip()
        if target and os.path.isdir(target):
            run_scan(target)
            st.rerun()
        else:
            st.error("Enter a folder that exists on this PC.")

    missing_rows = missing_metadata_rows_on_disk(all_movies)
    if missing_rows:
        st.space("small")
        if st.button(
            f"Fetch missing info ({len(missing_rows)})",
            icon=":material/refresh:",
            width="stretch",
            key="fetch_missing_btn",
        ):
            fetch_missing(all_movies)
            st.rerun()
        st.caption(f"{len(missing_rows)} movies still need posters or IMDb info.")

    st.space("small")
    if st.button("API keys", icon=":material/key:", width="stretch", key="settings_btn"):
        open_settings()

    keys = _get_api_keys()
    if not keys.get("omdb"):
        st.warning("Add your OMDb API key to fetch IMDb ratings.")

    scan_msg = st.session_state.pop("scan_msg", None)
    if scan_msg:
        kind, text = scan_msg
        (st.success if kind == "success" else st.warning)(text)


# ---------------------------------------------------------------- header & filters

st.title("Local movies", anchor=False)

with st.container(horizontal=True, vertical_alignment="bottom"):
    search = st.text_input(
        "Search",
        type="search",
        placeholder="Search title or synopsis…",
        label_visibility="collapsed",
        key="search_input",
    )
    sort = st.selectbox(
        "Sort by",
        ["IMDb rating (highest)", "IMDb rating (lowest)", "Release year (newest)", "Title (A–Z)"],
        key="sort_select",
    )

genre_options = sorted({
    genre.strip()
    for movie in all_movies
    for genre in (movie.get("genres") or "").split(",")
    if genre.strip()
})

if genre_options:
    selected_genres = st.pills(
        "Filter by genre / mood",
        genre_options,
        selection_mode="multi",
        key="genre_pills",
    )
else:
    selected_genres = []

min_rating = st.segmented_control(
    "Minimum IMDb rating",
    ["Any", "6.0+", "7.0+", "7.5+", "8.0+"],
    default="Any",
    key="min_rating_control",
)


# ---------------------------------------------------------------- filter & sort

filtered = list(all_movies)

query = (search or "").strip().lower()
if query:
    filtered = [
        m for m in filtered
        if query in " ".join([
            m.get("title") or "",
            m.get("parsed_title") or "",
            m.get("plot") or "",
            m.get("genres") or "",
        ]).lower()
    ]

if selected_genres:
    filtered = [
        m for m in filtered
        if any(g.strip() in selected_genres for g in (m.get("genres") or "").split(","))
    ]

min_r = 0.0 if min_rating in (None, "Any") else float(str(min_rating).rstrip("+"))
if min_r:
    filtered = [m for m in filtered if rating_value(m) >= min_r]

cards = build_cards(filtered)


def _card_item(card: dict) -> dict:
    return card["movie"] if card["kind"] == "movie" else card


if sort == "Title (A–Z)":
    cards.sort(key=lambda c: display_title(_card_item(c)).lower())
elif sort == "IMDb rating (lowest)":
    cards.sort(key=lambda c: (rating_value(_card_item(c)) == 0.0, rating_value(_card_item(c))))
elif sort == "Release year (newest)":
    cards.sort(key=lambda c: display_year(_card_item(c)) or 0, reverse=True)
else:
    cards.sort(key=lambda c: rating_value(_card_item(c)), reverse=True)

total_cards = len(build_cards(all_movies))
folder_label = f"{active_folder} · " if active_folder else ""
if len(cards) != total_cards:
    st.caption(f"{folder_label}Showing {len(cards)} of {total_cards} movies")
else:
    st.caption(f"{folder_label}{total_cards} movies")


# ---------------------------------------------------------------- poster grid

def _page_top_changed():
    st.session_state["page_bottom"] = st.session_state["page_top"]


def _page_bottom_changed():
    st.session_state["page_top"] = st.session_state["page_bottom"]


num_pages = max(1, math.ceil(len(cards) / CARDS_PER_PAGE))
for _key in ("page_top", "page_bottom"):
    if st.session_state.get(_key, 1) > num_pages:
        st.session_state[_key] = num_pages

if num_pages > 1:
    page = st.pagination(num_pages, key="page_top", on_change=_page_top_changed)
else:
    page = 1

start = (page - 1) * CARDS_PER_PAGE
page_cards = cards[start:start + CARDS_PER_PAGE]

if not cards:
    st.info("No movies match your current filters.")
else:
    with st.grid(4, gap="medium"):
        for card in page_cards:
            is_series = card["kind"] == "series"
            movie = _card_item(card)
            title = display_title(movie)
            year = display_year(movie)
            card_id = f"s_{card['series_key']}" if is_series else f"m_{movie['id']}"

            with st.container(border=True, height="stretch"):
                path = poster_path(movie)
                if path:
                    st.image(str(path), width="stretch", alt=f"{title} poster")
                else:
                    with st.container(border=True):
                        icon = ":material/tv:" if is_series else ":material/movie:"
                        st.markdown(f"**{icon} {title}**")
                        st.caption(str(year) if year else "Poster unavailable")

                title_line = f"**{title}** ({year})" if year else f"**{title}**"
                st.markdown(title_line)

                _rating_badge(movie)
                st.caption(format_genres(movie.get("genres")))
                st.caption(short_synopsis(movie.get("plot")))

                st.space("stretch")
                d_col, o_col = st.columns(2, gap="small")
                with d_col:
                    if st.button(
                        "Details",
                        icon=":material/info:",
                        width="stretch",
                        key=f"details_{card_id}",
                    ):
                        if is_series:
                            show_series_details(card["series_key"], active_folder)
                        else:
                            show_details(movie["id"])
                with o_col:
                    if st.button(
                        "Open",
                        icon=":material/folder_open:",
                        width="stretch",
                        key=f"open_{card_id}",
                    ):
                        open_folder_in_explorer(movie.get("file_path") or "")
                        st.toast("Opened in Explorer")

    if num_pages > 1:
        st.pagination(num_pages, key="page_bottom", on_change=_page_bottom_changed)
