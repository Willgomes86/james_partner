from datetime import datetime, timedelta

from james_partner.context import RollingContext


def test_context_discards_entries_outside_time_window() -> None:
    context = RollingContext(minutes=5)
    now = datetime(2026, 8, 25, 14, 0, 0)
    context.add("antigo", now - timedelta(minutes=6))
    context.add("recente", now - timedelta(minutes=1))

    rendered = context.render(now)

    assert "antigo" not in rendered
    assert "recente" in rendered


def test_context_respects_character_limit() -> None:
    context = RollingContext(minutes=60, max_characters=12)
    now = datetime(2026, 8, 25, 14, 0, 0)
    context.add("primeiro", now)
    context.add("segundo", now)

    assert "primeiro" not in context.render(now)
    assert "segundo" in context.render(now)

