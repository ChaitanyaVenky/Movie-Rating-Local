"""Turns database rows into the JSON the web UI renders."""
from moods import GENRE_ICONS, classify, split_genres
from scanner import build_cards


def _movie_item(m: dict) -> dict:
    return {
        "key": f"m{m['id']}",
        "kind": "movie",
        "ids": [m["id"]],
        "title": m.get("title") or m.get("parsed_title") or "Unknown title",
        "year": m.get("year") or m.get("parsed_year"),
        "rating": m.get("imdb_rating") if isinstance(m.get("imdb_rating"), (int, float)) else None,
        "votes": m.get("imdb_votes"),
        "genres": split_genres(m.get("genres")),
        "plot": m.get("plot") or "",
        "director": m.get("director") or "",
        "actors": m.get("actors") or "",
        "runtime": m.get("runtime"),
        "resolution": m.get("resolution"),
        "size": m.get("file_size_bytes"),
        "path": m.get("file_path"),
        "watched": bool(m.get("watched")),
        "favorite": bool(m.get("is_favorite")),
        "matched": m.get("status") == "matched" and bool(m.get("title")),
    }


def _series_item(card: dict, rows_by_id: dict) -> dict:
    eps = [rows_by_id[i] for i in card["ids"] if i in rows_by_id]
    rep = next((e for e in eps if e.get("title")), eps[0])
    item = _movie_item(rep)
    item.update({
        "key": f"s_{card['series_key']}",
        "kind": "series",
        "ids": card["ids"],
        "title": card["title"],
        "year": card["year"],
        "rating": card["imdb_rating"],
        "resolution": card["resolution"],
        "size": card["file_size_bytes"],
        "seasons": card["seasons"],
        "episode_count": card["episode_count"],
        "watched": all(e.get("watched") for e in eps),
        "favorite": any(e.get("is_favorite") for e in eps),
    })
    return item


def build_items(rows: list[dict]) -> list[dict]:
    rows_by_id = {r["id"]: r for r in rows}
    items = []
    for card in build_cards(rows):
        item = _series_item(card, rows_by_id) if card["kind"] == "series" else _movie_item(card["movie"])
        genres_csv = ", ".join(item["genres"])
        primary, moods = classify(genres_csv, item["plot"])
        item["mood"] = primary
        item["moods"] = moods
        item["genre_icon"] = GENRE_ICONS.get(item["genres"][0], "🎞️") if item["genres"] else "🎞️"
        items.append(item)
    return items


def library_stats(items: list[dict]) -> dict:
    rated = [i["rating"] for i in items if i["rating"]]
    minutes = sum((i["runtime"] or 0) for i in items if i["kind"] == "movie")
    return {
        "total": len(items),
        "watched": sum(1 for i in items if i["watched"]),
        "favorites": sum(1 for i in items if i["favorite"]),
        "avg_rating": round(sum(rated) / len(rated), 1) if rated else None,
        "hours": round(minutes / 60),
    }
