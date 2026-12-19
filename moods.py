"""Mood classification: turns genres + synopsis text into a "what do I feel like watching" bucket."""
import re

# key -> (label, icon, accent colour, genre weights, synopsis keywords)
MOODS: dict[str, dict] = {
    "mind": {
        "label": "Mind-bending",
        "icon": "🌀",
        "color": "#b8a1ff",
        "genres": {"Sci-Fi": 3, "Mystery": 2, "Fantasy": 1, "Thriller": 1},
        "words": ["dream", "reality", "time", "memory", "mind", "simulation", "parallel", "universe",
                  "future", "alien", "space", "machine", "experiment", "identity", "secret"],
    },
    "edge": {
        "label": "Edge of your seat",
        "icon": "🔪",
        "color": "#f2a5a0",
        "genres": {"Thriller": 3, "Horror": 3, "Mystery": 2, "Crime": 1},
        "words": ["killer", "murder", "chase", "hostage", "escape", "haunted", "terror", "detective",
                  "serial", "kidnap", "survive", "stalk", "trapped", "investigat"],
    },
    "action": {
        "label": "Action-packed",
        "icon": "💥",
        "color": "#ffb870",
        "genres": {"Action": 3, "Sport": 1, "Adventure": 1},
        "words": ["fight", "mission", "agent", "explosion", "heist", "assassin", "soldier", "battle",
                  "rescue", "mercenary", "combat", "bomb", "revenge", "chase"],
    },
    "epic": {
        "label": "Epic & adventurous",
        "icon": "🗡️",
        "color": "#e6c96a",
        "genres": {"Adventure": 3, "Fantasy": 3, "War": 2, "History": 2, "Western": 2},
        "words": ["quest", "kingdom", "empire", "ring", "war", "legend", "king", "journey", "ancient",
                  "warrior", "army", "magic", "sword", "rome", "dragon"],
    },
    "feelgood": {
        "label": "Feel-good & fun",
        "icon": "😄",
        "color": "#8fd5a6",
        "genres": {"Comedy": 3, "Family": 3, "Animation": 2, "Musical": 2, "Music": 1},
        "words": ["hilarious", "friends", "party", "funny", "wedding", "road trip", "teenager", "prank",
                  "silly", "fun", "adventure", "dog", "kids", "school"],
    },
    "heart": {
        "label": "Heartfelt",
        "icon": "💗",
        "color": "#f0a6ca",
        "genres": {"Romance": 3, "Drama": 2, "Biography": 2, "Music": 1},
        "words": ["love", "family", "loss", "friendship", "hope", "father", "mother", "grief", "dream",
                  "true story", "marriage", "heart", "life", "relationship"],
    },
    "dark": {
        "label": "Dark & gritty",
        "icon": "🌑",
        "color": "#a8b0bd",
        "genres": {"Crime": 3, "Film-Noir": 3, "Drama": 1, "Thriller": 1},
        "words": ["gang", "mob", "corrupt", "prison", "violence", "drug", "cartel", "mafia", "underworld",
                  "criminal", "police", "gangster", "vengeance"],
    },
}

FALLBACK = {"label": "Something different", "icon": "🎞️", "color": "#9ecaff"}
FALLBACK_KEY = "other"

GENRE_ICONS = {
    "Action": "💥", "Adventure": "🧭", "Animation": "🎨", "Biography": "📖", "Comedy": "😂",
    "Crime": "🕵️", "Documentary": "🎥", "Drama": "🎭", "Family": "👨‍👩‍👧", "Fantasy": "🧙",
    "Film-Noir": "🌃", "History": "🏛️", "Horror": "👻", "Music": "🎵", "Musical": "🎶",
    "Mystery": "🔎", "Romance": "💞", "Sci-Fi": "🚀", "Sport": "🏅", "Thriller": "😱",
    "War": "🎖️", "Western": "🤠",
}


def split_genres(genres: str | None) -> list[str]:
    seen: list[str] = []
    for part in (genres or "").split(","):
        name = part.strip()
        if name and name not in seen:
            seen.append(name)
    return seen


def mood_scores(genres: str | None, plot: str | None) -> dict[str, int]:
    genre_list = split_genres(genres)
    text = (plot or "").lower()
    scores: dict[str, int] = {}
    for key, mood in MOODS.items():
        score = sum(mood["genres"].get(g, 0) for g in genre_list)
        for word in mood["words"]:
            if re.search(r"\b" + re.escape(word), text):
                score += 1
        if score:
            scores[key] = score
    return scores


def classify(genres: str | None, plot: str | None) -> tuple[str, list[str]]:
    """Return (primary_mood_key, all_matching_mood_keys ordered by strength)."""
    scores = mood_scores(genres, plot)
    # Ties favour the order moods are declared in MOODS (most distinctive first).
    order = {k: i for i, k in enumerate(MOODS)}
    ranked = sorted(scores, key=lambda k: (-scores[k], order[k]))
    strong = [k for k in ranked if scores[k] >= 2]
    if not strong:
        return FALLBACK_KEY, []
    return strong[0], strong[:3]


def mood_catalog() -> list[dict]:
    items = [{"key": k, "label": m["label"], "icon": m["icon"], "color": m["color"]} for k, m in MOODS.items()]
    items.append({"key": FALLBACK_KEY, **FALLBACK})
    return items
