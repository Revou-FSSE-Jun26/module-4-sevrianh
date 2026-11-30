"""Property 10: Analytics sums (T-47).

Validates: Requirements 11.8, 11.9.

No property-testing library is allowed (TC-02, TC-03): a seeded random loop over plain pytest,
with the seed printed in every failure message. Event timestamps are explicit UTC datetimes
placed relative to the requested window, so the test does not depend on the machine time zone
or on the time of day.
"""
import random
import uuid
from collections import Counter
from datetime import date, datetime, time, timedelta, timezone

from app.blueprints.analytics.service import get_board_analytics_service
from app.extensions import db
from app.models import ActivityEventEntity
from app.utils.time import utc_now

SEED = 20_130_047
ITERATIONS = 120
MAX_COLUMNS = 5
MAX_CARDS = 12
MAX_EVENTS = 25
EVENT_TYPES = ('card_created', 'card_updated', 'card_moved', 'card_deleted')


def _at(day: date, rng: random.Random) -> datetime:
    """Random UTC instant inside the given UTC calendar day."""
    base = datetime.combine(day, time.min, tzinfo=timezone.utc)
    return base + timedelta(seconds=rng.randint(0, 86_399))


def _day_edge(day: date, rng: random.Random) -> datetime:
    """UTC instant on the first or last second of the given day."""
    base = datetime.combine(day, time.min, tzinfo=timezone.utc)
    return base + timedelta(seconds=rng.choice((0, 86_399)))


def _build_cards(factory, rng, board, admin):
    """Columns (live and soft-deleted) and Cards (live and soft-deleted) for one Board."""
    columns = [
        factory.column(board=board, order=1000 * (n + 1))
        for n in range(rng.randint(0, MAX_COLUMNS))
    ]
    for n in range(rng.randint(0, 2)):
        gone = factory.column(board=board, order=100_000 + n, deleted_at=utc_now())
        factory.card(column=gone, created_by=admin, order=1000)
    cards, live_per_column = [], Counter()
    for n in range(rng.randint(0, MAX_CARDS) if columns else 0):
        col = rng.choice(columns)
        deleted = rng.random() < 0.3
        cards.append(factory.card(
            column=col, created_by=admin, order=1000 * (n + 1),
            deleted_at=utc_now() if deleted else None,
        ))
        if not deleted:
            live_per_column[str(col.id)] += 1
    return columns, cards, live_per_column


def _event_time(rng, start, end):
    """Mostly inside [start, end], sometimes 1 to 3 days outside it; always explicit UTC."""
    kind = rng.random()
    if kind < 0.7:
        day = start + timedelta(days=rng.randrange((end - start).days + 1))
        return _day_edge(day, rng) if rng.random() < 0.3 else _at(day, rng)
    if kind < 0.85:
        return _day_edge(start - timedelta(days=rng.randint(1, 3)), rng)
    return _day_edge(end + timedelta(days=rng.randint(1, 3)), rng)


def _add_events(rng, board, actors, cards, start, end):
    """Insert random events; return the oracle count per ISO day."""
    expected = Counter()
    for _ in range(rng.randint(0, MAX_EVENTS)):
        created = _event_time(rng, start, end)
        card = rng.choice(cards) if cards and rng.random() < 0.8 else None
        db.session.add(ActivityEventEntity(
            board_id=board.id,
            actor_id=rng.choice(actors).id,
            event_type=rng.choice(EVENT_TYPES) if card else 'comment_added',
            entity_type='card' if card else 'comment',
            entity_id=card.id if card else uuid.uuid4(),
            created_at=created,
        ))
        counted = card is None or card.deleted_at is None
        if counted and start <= created.date() <= end:
            expected[created.date().isoformat()] += 1
    db.session.commit()
    return expected


def test_analytics_sums_match_oracle(factory):
    rng = random.Random(SEED)
    admin = factory.user()
    member = factory.user()
    team = factory.team(owner=admin)
    factory.membership(team=team, user=admin, role='admin')
    factory.membership(team=team, user=member, role='member')
    far_past = utc_now().date() - timedelta(days=200)

    for i in range(ITERATIONS):
        board = factory.board(team=team)
        columns, cards, live_per_column = _build_cards(factory, rng, board, admin)
        start = far_past + timedelta(days=rng.randint(0, 100))
        end = start + timedelta(days=rng.randint(0, 13))
        expected_days = _add_events(rng, board, [admin, member], cards, start, end)

        res = get_board_analytics_service(
            board.id, {'start_date': start, 'end_date': end}, admin.id)

        msg = f'seed={SEED} iteration={i} start={start} end={end}'
        got_columns = {c['column_id']: c['count'] for c in res['cards_per_column']}
        assert got_columns == {str(c.id): live_per_column[str(c.id)] for c in columns}, msg
        total_live = sum(1 for c in cards if c.deleted_at is None)
        assert sum(got_columns.values()) == total_live, f'{msg} want={total_live}'

        in_window = (end - start).days + 1
        got_days = {d['date']: d['count'] for d in res['activity_per_day']}
        want_days = {(start + timedelta(days=n)).isoformat(): 0 for n in range(in_window)}
        want_days.update(expected_days)
        assert len(res['activity_per_day']) == in_window, msg
        assert got_days == want_days, f'{msg} got={got_days} want={want_days}'
        assert sum(got_days.values()) == sum(expected_days.values()), msg


# --- Property 14: Completed-this-week window (T-48) --------------------------------------
# Validates: Requirements 24.7, 24.8.

SEED_WEEK = 20_140_048
WEEK_ITERATIONS = 120
SECOND = timedelta(seconds=1)
# Fixed clock instants: Monday 00:00:00 exactly, Sunday 23:59:59, ISO-year boundaries.
SPECIAL_NOWS = (
    datetime(2024, 1, 1, 0, 0, 0, tzinfo=timezone.utc),
    datetime(2023, 12, 31, 23, 59, 59, tzinfo=timezone.utc),
    datetime(2021, 1, 3, 23, 59, 59, tzinfo=timezone.utc),
    datetime(2020, 12, 28, 0, 0, 0, tzinfo=timezone.utc),
    datetime(2024, 12, 30, 0, 0, 0, tzinfo=timezone.utc),
    datetime(2025, 1, 1, 12, 0, 0, tzinfo=timezone.utc),
)


def _oracle_monday(now: datetime) -> datetime:
    year, week, _ = now.isocalendar()
    return datetime.fromisocalendar(year, week, 1).replace(tzinfo=timezone.utc)


def _random_now(rng: random.Random, i: int) -> datetime:
    if i < len(SPECIAL_NOWS):
        return SPECIAL_NOWS[i]
    monday = datetime(2019, 1, 7, tzinfo=timezone.utc) + timedelta(weeks=rng.randint(0, 400))
    edge = rng.choice((0, 0, 604_799, None))
    return monday + timedelta(seconds=rng.randint(0, 604_799) if edge is None else edge)


def _completed_at(rng: random.Random, monday: datetime):
    kind = rng.random()
    if kind < 0.1:
        return None
    if kind < 0.3:
        return monday + rng.choice((-SECOND, timedelta(0), SECOND))
    if kind < 0.6:
        return monday - timedelta(seconds=rng.randint(1, 8 * 86_400))
    return monday + timedelta(seconds=rng.randint(0, 7 * 86_400))


def test_completed_this_week_matches_oracle(factory, monkeypatch):
    rng = random.Random(SEED_WEEK)
    admin = factory.user()
    team = factory.team(owner=admin)
    factory.membership(team=team, user=admin, role='admin')
    clock = {}
    monkeypatch.setattr(
        'app.blueprints.analytics.service.utc_now', lambda: clock['now'])
    day = datetime.now(timezone.utc).date()

    for i in range(WEEK_ITERATIONS):
        now = _random_now(rng, i)
        clock['now'] = now
        monday = _oracle_monday(now)
        board = factory.board(team=team)
        column = factory.column(board=board, order=1000)
        expected = 0
        for n in range(rng.randint(0, 12)):
            done_at = _completed_at(rng, monday)
            deleted = rng.random() < 0.3
            factory.card(
                column=column, created_by=admin, order=1000 * (n + 1),
                completed_at=done_at,
                deleted_at=utc_now() if deleted else None,
            )
            if done_at is not None and done_at >= monday and not deleted:
                expected += 1

        res = get_board_analytics_service(
            board.id, {'start_date': day, 'end_date': day}, admin.id)
        assert res['completed_this_week'] == expected, (
            f'seed={SEED_WEEK} iteration={i} now={now.isoformat()} '
            f'monday={monday.isoformat()} want={expected} got={res["completed_this_week"]}')
