import os
import re

from database import get_connection

VIDEO_EXTENSIONS = {".mp4", ".mkv", ".avi", ".mov", ".wmv", ".m4v"}
MIN_FILE_SIZE_BYTES = 50 * 1024 * 1024
SAMPLE_MARKER = "sample"

RELEASE_TAG_REGEX = re.compile(
    r"\b(?:[0-9]{3,4}p|4K|2160p|BluRay|Blu-ray|BRRip|BRrip|DVDrip|DVDRip|WEBRip|WEBDL|WEB-?DL|WEBD|"
    r"HDTV|HDCam|HDRip|x264|x265|HEVC|XviD|DivX|xvid|AAC2|AAC5|YIFY|RGY|CAM|CAMRip|TS|HR|Web|Repack|Proper|"
    r"Limited|Directors?Cut|Imax|Extended|Unrated|Collectors?Cut|Remastered|Restored|3D|2D)\b",
    re.IGNORECASE,
)

# Explicit TV naming patterns: S01E01, 1x01, Season 1, Episode 1, E01.
TV_SXXE_REGEX = re.compile(r"\bS(\d{1,2})[ ._-]?E(\d{1,3})\b", re.IGNORECASE)
TV_NXN_REGEX = re.compile(r"\b(\d{1,2})x(\d{1,3})\b")
TV_SEASON_REGEX = re.compile(r"\bSeason[ ._-]?(\d{1,3})\b", re.IGNORECASE)
TV_EPISODE_REGEX = re.compile(r"\b(?:Episode|Ep)[ ._-]?(\d{1,3})\b", re.IGNORECASE)
TV_E_REGEX = re.compile(r"\bE(\d{1,3})\b")
SEASON_FOLDER_REGEX = re.compile(r"^Season[ ._-]?(\d{1,3})$", re.IGNORECASE)

RESOLUTION_PATTERNS = [
    (re.compile(r"\b(?:2160p|4K|UHD)\b", re.IGNORECASE), "4K"),
    (re.compile(r"\b1080[pi]\b", re.IGNORECASE), "1080p"),
    (re.compile(r"\b720[pi]\b", re.IGNORECASE), "720p"),
    (re.compile(r"\b(?:480p|576p|SD)\b", re.IGNORECASE), "SD"),
]
RESOLUTION_RANK = {"4K": 4, "1080p": 3, "720p": 2, "SD": 1, None: 0}


def normalize_path(path: str) -> str:
    """Return a canonical OS path so forward/backslash variants never duplicate rows."""
    return os.path.normpath(os.path.abspath(path)) if path else ""


def extract_resolution(name: str):
    for pattern, label in RESOLUTION_PATTERNS:
        if pattern.search(name or ""):
            return label
    return None


def series_slug(title):
    if not title:
        return None
    slug = re.sub(r"[^a-z0-9]+", "_", str(title).lower()).strip("_")
    return slug or None


def is_video_file(filename: str) -> bool:
    return os.path.splitext(filename)[1].lower() in VIDEO_EXTENSIONS


def is_skippable(filename: str, file_size_bytes: int) -> bool:
    if SAMPLE_MARKER.lower() in filename.lower():
        return True
    if file_size_bytes < MIN_FILE_SIZE_BYTES:
        return True
    return False


def _strip_tv_tokens(text: str) -> str:
    text = TV_SXXE_REGEX.sub(" ", text)
    text = TV_NXN_REGEX.sub(" ", text)
    text = TV_SEASON_REGEX.sub(" ", text)
    text = TV_EPISODE_REGEX.sub(" ", text)
    text = TV_E_REGEX.sub(" ", text)
    return text


def _parse_with_regex(name_without_ext: str, parent_folder: str = None) -> dict:
    cleaned = re.sub(r"[()\[\]{}]", " ", name_without_ext)
    cleaned = RELEASE_TAG_REGEX.sub(" ", cleaned)
    tokens = [t for t in re.split(r"[^A-Za-z0-9]+", cleaned) if t]
    year = None
    title_tokens = []
    for token in tokens:
        if re.fullmatch(r"\d{4}", token) and 1900 <= int(token) <= 2100:
            year = int(token)
        else:
            title_tokens.append(token)
    title = " ".join(title_tokens).strip()
    if parent_folder:
        parent_name = os.path.basename(str(parent_folder))
        parent_name = re.sub(r"[()\[\]{}]", " ", parent_name)
        parent_name = RELEASE_TAG_REGEX.sub(" ", parent_name)
        parent_tokens = [t for t in re.split(r"[^A-Za-z0-9]+", parent_name) if t]
        parent_year = None
        parent_title_tokens = []
        for token in parent_tokens:
            if re.fullmatch(r"\d{4}", token) and 1900 <= int(token) <= 2100:
                parent_year = int(token)
            else:
                parent_title_tokens.append(token)
        if not title and parent_title_tokens:
            title = " ".join(parent_title_tokens).strip()
        if not year and parent_year:
            year = parent_year
    return {"title": title or None, "year": year, "imdb_id": None}


def parse_movie_filename(filename: str, parent_folder: str = None, season_hint: int = None) -> dict:
    result = {
        "title": None,
        "year": None,
        "imdb_id": None,
        "media_type": "movie",
        "series_key": None,
        "season": None,
        "episode": None,
        "resolution": None,
    }
    base = os.path.splitext(filename)[0]
    result["resolution"] = extract_resolution(filename) or extract_resolution(parent_folder or "")

    # Detect TV strictly from explicit markers so bare numbers like "1080" in
    # "Gladiator.EXTENDED.2000.1080.BrRip.mp4" are never misread as S10E80.
    season = None
    episode = None
    is_tv = False

    match = TV_SXXE_REGEX.search(base)
    if match:
        is_tv = True
        season = int(match.group(1))
        episode = int(match.group(2))
    match = TV_NXN_REGEX.search(base)
    if match and int(match.group(1)) <= 40 and int(match.group(2)) <= 200:
        is_tv = True
        season = season if season is not None else int(match.group(1))
        episode = episode if episode is not None else int(match.group(2))
    match = TV_SEASON_REGEX.search(base)
    if match:
        is_tv = True
        season = season if season is not None else int(match.group(1))
    if season is None and season_hint is not None:
        season = int(season_hint)
        is_tv = True
    if season is not None:
        is_tv = True
        match = TV_EPISODE_REGEX.search(base) or TV_E_REGEX.search(base)
        if match and episode is None:
            episode = int(match.group(1))

    try:
        import guessit

        guessed = guessit.guessit(filename)
        guessed_title = guessed.get("title") or guessed.get("release_title") or guessed.get("original_title")
        guessed_year = guessed.get("year")
        guessed_imdb = guessed.get("imdb_id") or guessed.get("imdb")
        if guessed_title:
            result["title"] = str(guessed_title)
        if guessed_year:
            result["year"] = int(guessed_year)
        if guessed_imdb:
            result["imdb_id"] = str(guessed_imdb)
        if is_tv:
            raw_season = guessed.get("season")
            raw_episode = guessed.get("episode")
            if isinstance(raw_season, list):
                raw_season = raw_season[0] if raw_season else None
            if isinstance(raw_episode, list):
                raw_episode = raw_episode[0] if raw_episode else None
            if season is None and raw_season is not None:
                season = int(raw_season)
            if episode is None and raw_episode is not None:
                episode = int(raw_episode)
    except Exception:
        pass

    if is_tv:
        result["media_type"] = "tv"
        result["season"] = season
        result["episode"] = episode
        stripped = _strip_tv_tokens(base)
        fb = _parse_with_regex(stripped, parent_folder=None)
        if not result["title"]:
            result["title"] = fb["title"]
        if not result["year"]:
            result["year"] = fb["year"]
        if not result["title"] or not result["year"]:
            pf = _parse_with_regex("", parent_folder=parent_folder)
            if not result["title"]:
                result["title"] = pf["title"]
            if not result["year"]:
                result["year"] = pf["year"]
        result["series_key"] = series_slug(result["title"] or parent_folder)
    elif not result["title"] or not result["year"]:
        fallback = _parse_with_regex(base, parent_folder=parent_folder)
        if not result["title"]:
            result["title"] = fallback["title"]
        if not result["year"]:
            result["year"] = fallback["year"]

    if not result["imdb_id"]:
        result["imdb_id"] = None
    return result


def discover_video_files(folder_path: str) -> list:
    root_folder = normalize_path(folder_path)
    found = []
    for root, _dirs, files in os.walk(root_folder):
        parent = os.path.basename(root)
        season_hint = None
        show_folder = parent
        season_match = SEASON_FOLDER_REGEX.match(parent)
        if season_match:
            season_hint = int(season_match.group(1))
            show_folder = os.path.basename(os.path.dirname(root)) or parent
        for filename in sorted(files):
            if not is_video_file(filename):
                continue
            full_path = normalize_path(os.path.join(root, filename))
            try:
                size = os.path.getsize(full_path)
            except OSError:
                continue
            if is_skippable(filename, size):
                continue
            parsed = parse_movie_filename(filename, parent_folder=show_folder, season_hint=season_hint)
            found.append({
                "file_path": full_path,
                "file_name": filename,
                "file_size_bytes": size,
                "parent_folder": parent,
                "parsed_title": parsed["title"],
                "parsed_year": parsed["year"],
                "imdb_id": parsed["imdb_id"],
                "media_type": parsed["media_type"],
                "series_key": parsed["series_key"],
                "season": parsed["season"],
                "episode": parsed["episode"],
                "resolution": parsed["resolution"],
            })
    return found


def file_in_db(file_path: str) -> bool:
    norm = normalize_path(file_path)
    conn = get_connection()
    row = conn.execute("SELECT id FROM movies WHERE file_path = ?", (norm,)).fetchone()
    conn.close()
    return row is not None


def best_resolution(rows: list):
    return max(
        (r.get("resolution") for r in rows),
        key=lambda res: RESOLUTION_RANK.get(res, 0),
        default=None,
    )


def build_cards(rows: list) -> list:
    """Group TV episodes sharing a series_key into a single series card."""
    cards = []
    groups = {}
    for m in rows:
        if m.get("media_type") == "tv" and m.get("series_key"):
            group = groups.get(m["series_key"])
            if group is None:
                group = {"kind": "series", "series_key": m["series_key"], "episodes": []}
                groups[m["series_key"]] = group
                cards.append(group)
            group["episodes"].append(m)
        else:
            cards.append({"kind": "movie", "movie": m})

    for card in cards:
        if card["kind"] != "series":
            continue
        eps = card["episodes"]
        matched = [e for e in eps if e.get("title")]
        rep = matched[0] if matched else eps[0]
        card["title"] = rep.get("title") or rep.get("parsed_title") or "Unknown series"
        card["year"] = next(
            (e.get("year") or e.get("parsed_year") for e in eps if e.get("year") or e.get("parsed_year")),
            None,
        )
        ratings = [e.get("imdb_rating") for e in eps if isinstance(e.get("imdb_rating"), (int, float))]
        card["imdb_rating"] = max(ratings) if ratings else None
        card["genres"] = rep.get("genres")
        card["plot"] = rep.get("plot")
        card["poster_local_path"] = next((e.get("poster_local_path") for e in eps if e.get("poster_local_path")), None)
        card["file_size_bytes"] = sum(e.get("file_size_bytes") or 0 for e in eps)
        card["file_path"] = rep.get("file_path")
        card["resolution"] = best_resolution(eps)
        card["status"] = "matched" if matched else (eps[0].get("status") or "unmatched")
        card["error_message"] = None if matched else next(
            (e.get("error_message") for e in eps if e.get("error_message")), None
        )
        card["seasons"] = len({e.get("season") for e in eps if e.get("season") is not None}) or 1
        card["episode_count"] = len(eps)
        card["ids"] = [e["id"] for e in eps]
    return cards
