"""Read-time story rules, free of numpy so the API image can import them."""

from datetime import datetime, timedelta


def story_status(last_published_at: datetime, now: datetime) -> str:
    """developing: new coverage in the last 12 h; stable: within 72 h; else ended."""
    age = now - last_published_at
    if age <= timedelta(hours=12):
        return "developing"
    if age <= timedelta(hours=72):
        return "stable"
    return "ended"


def trend_score(articles_24h: int, publishers_24h: int) -> float:
    """Recent volume, boosted for independent publishers (rule, not AI)."""
    if articles_24h <= 0:
        return 0.0
    return articles_24h * (1 + 0.5 * max(publishers_24h - 1, 0))
