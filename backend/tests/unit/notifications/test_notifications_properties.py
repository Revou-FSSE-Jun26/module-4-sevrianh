"""Property 8: Notification deduplication and no self-notification (T-38).

Validates: Requirements 9.1, 9.2, 9.3, 9.4.

No property-testing library is allowed (TC-02, TC-03): a seeded random loop over plain pytest,
with the seed printed in every failure message.
"""
import math
import random
from collections import Counter
from datetime import datetime, timedelta, timezone

import pytest
from marshmallow import ValidationError

from app.blueprints.notifications import service as svc
from app.blueprints.notifications.schema import NotificationQuerySchema
from app.extensions import db
from app.models import NotificationEntity

SEED = 20_130_038
ITERATIONS = 150
MAX_TOKENS = 8
AFTER = ('', ' ', '.', ',', ';', ':', '!', '?', ')', '-', '\n', '"')
BEFORE = ('', ' ', '(', '"', '\n', '"', '- ')
WORDS = ('please', 'review', 'this', 'thanks', 'hi', 'ok')
OUTSIDERS = ('outsider', 'nobody_here', 'zed_99')
TOO_SHORT = ('ab', 'a', 'bo')
TOO_LONG = 'x' * 31


def _case_variant(rng, name):
    return ''.join(ch.upper() if rng.random() < 0.5 else ch for ch in name)


def _pick_name(rng, members):
    """Return (written name, lowercase Team member it names or None)."""
    kind = rng.random()
    if kind < 0.7:
        member = rng.choice(members)
        return _case_variant(rng, member), member
    if kind < 0.85:
        return _case_variant(rng, rng.choice(OUTSIDERS)), None
    if kind < 0.95:
        return rng.choice(TOO_SHORT), None
    return TOO_LONG, None


def _build_body(rng, members):
    """Random Comment body and the oracle set of mentioned member usernames."""
    parts, mentioned = [], set()
    for _ in range(rng.randint(0, MAX_TOKENS)):
        if rng.random() < 0.3:
            parts.append(rng.choice(WORDS))
            continue
        written, member = _pick_name(rng, members)
        if written == TOO_LONG:
            parts.append(f'{rng.choice(BEFORE)}@{written}{rng.choice(AFTER)}')
            continue
        parts.append(f'{rng.choice(BEFORE)}@{written}{rng.choice(AFTER)}')
        if member is not None:
            mentioned.add(member)
    return ' '.join(parts), mentioned


def test_mentions_notify_each_team_member_once_and_never_the_author(factory, world):
    rng = random.Random(SEED)
    members = ['alice', 'bob', 'carol']
    ids = {m: getattr(world, m).id for m in members}
    seen_self = seen_repeat = seen_outsider = 0
    for i in range(ITERATIONS):
        label = f'seed={SEED} iteration={i}'
        author = rng.choice(members)
        body, mentioned = _build_body(rng, members)
        lowered = body.lower()
        seen_self += author in mentioned
        seen_repeat += any(lowered.count(f'@{m}') > 1 for m in members)
        seen_outsider += any(f'@{o}' in lowered for o in OUTSIDERS)
        comment = factory.comment(world.card, getattr(world, author), content=body)
        factory.session.commit()

        svc.create_mention_notifications_service(
            comment.id, body, ids[author], author.title(), world.card.title, world.team.id)
        db.session.commit()

        rows = db.session.query(NotificationEntity).filter_by(comment_id=comment.id).all()
        recipients = Counter(r.recipient_id for r in rows)
        expected = {ids[m] for m in mentioned if m != author}
        msg = f'{label} body={body!r} author={author}'
        assert set(recipients) == expected, f'{msg} recipients={set(recipients)} want={expected}'
        assert all(n == 1 for n in recipients.values()), f'{msg} duplicate Notification'
        assert ids[author] not in recipients, f'{msg} author notified'
        assert len(rows) == len(expected), f'{msg} row count {len(rows)}'
        assert all(r.type == 'mention' and not r.is_read for r in rows), msg

        again = svc.create_mention_notifications_service(
            comment.id, body, ids[author], author.title(), world.card.title, world.team.id)
        assert again == [], f'{msg} repeat call created Notifications'
        db.session.rollback()
    assert seen_self and seen_repeat and seen_outsider, f'seed={SEED} cases not exercised'


# --- Property 15: Pagination arithmetic (T-39), Validates: Requirements 9.7 ---

PAGE_SEED = 20_150_039
MAX_TOTAL = 30
TIE_STAMPS = 6


def _seed_notifications(factory, world, rng, total, comments):
    """Create `total` Notifications for bob, with tied timestamps and random read flags."""
    base = datetime(2030, 1, 1, tzinfo=timezone.utc)
    notes = []
    for comment in comments[:total]:
        note = NotificationEntity(
            recipient_id=world.bob.id, comment_id=comment.id, type='mention',
            message='m', is_read=rng.random() < 0.5,
            created_at=base + timedelta(minutes=rng.randrange(TIE_STAMPS)),
        )
        db.session.add(note)
        notes.append(note)
    db.session.commit()
    return notes


def _all_pages(bob_id, per_page):
    pages, page = [], 1
    while True:
        res = svc.list_notifications_service(bob_id, {'page': page, 'per_page': per_page})
        pages.append(res)
        if page >= max(res['total_pages'], 1):
            return pages
        page += 1


def test_pagination_arithmetic_and_full_ordered_coverage(factory, world):
    rng = random.Random(PAGE_SEED)
    comments = [factory.comment(world.card, world.alice, content=f'c{i}')
                for i in range(MAX_TOTAL)]
    factory.session.commit()
    pairs = [(0, 1), (0, 50), (MAX_TOTAL, 1), (MAX_TOTAL, 10), (MAX_TOTAL, 15), (20, 20),
             (21, 20), (1, 50), (MAX_TOTAL, 50)]
    pairs += [(rng.randint(0, MAX_TOTAL), rng.randint(1, 50)) for _ in range(40)]
    for i, (total, per_page) in enumerate(pairs):
        msg = f'seed={PAGE_SEED} iteration={i} total={total} per_page={per_page}'
        notes = _seed_notifications(factory, world, rng, total, comments)
        want_ids = [n.id for n in sorted(notes, key=lambda n: (n.created_at, n.id), reverse=True)]
        unread = sum(1 for n in notes if not n.is_read)
        pages = _all_pages(world.bob.id, per_page)
        first = pages[0]
        expected_pages = 0 if total == 0 else math.ceil(total / per_page)
        assert first['total'] == total, msg
        assert first['total_pages'] == expected_pages, f'{msg} got {first["total_pages"]}'
        for requested_page, res in enumerate(pages, start=1):
            assert res['unread_count'] == unread, f'{msg} unread_count'
            assert (res['page'], res['per_page'], res['total']) == (
                requested_page, per_page, total), msg
            assert len(res['items']) <= per_page, msg
        got_ids = [item['id'] for res in pages for item in res['items']]
        assert got_ids == want_ids, f'{msg} concatenated pages differ from documented order'
        assert len(set(got_ids)) == total, f'{msg} duplicate or missing Notification'
        beyond = svc.list_notifications_service(
            world.bob.id, {'page': expected_pages + 1, 'per_page': per_page})
        assert beyond['items'] == [], f'{msg} page beyond last not empty'
        assert beyond['total'] == total and beyond['total_pages'] == expected_pages, msg
        db.session.query(NotificationEntity).delete()
        db.session.commit()


def test_notification_query_defaults_and_per_page_bounds():
    schema = NotificationQuerySchema()
    assert schema.load({}) == {'page': 1, 'per_page': 10}
    assert schema.load({'per_page': '1'})['per_page'] == 1
    assert schema.load({'per_page': '50'})['per_page'] == 50
    for bad in ({'per_page': '0'}, {'per_page': '51'}, {'page': '0'}, {'per_page': 'x'}):
        with pytest.raises(ValidationError):
            schema.load(bad)
