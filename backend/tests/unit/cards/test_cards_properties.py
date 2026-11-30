"""Property 13: Soft-delete retention (T-28); Property 1: Active order invariant (T-30).

Validates: Requirements 6.16 (P13); 5.13, 6.10, 26.7, 26.8 (P1).

No property-testing library is allowed (TC-02, TC-03): a seeded random loop over plain pytest,
with the seed printed in every failure message.
"""
import random

from app.blueprints.cards import service as svc
from app.blueprints.columns import service as col_svc
from app.exceptions import OrderConflictError
from app.extensions import db
from app.models import (
    ActivityEventEntity,
    BoardColumnEntity,
    CardCommentEntity,
    CardEntity,
    NotificationEntity,
)
from app.utils.card_helpers import record_card_activity
from app.utils.time import utc_now

SEED = 20_130_028
ITERATIONS = 100
MAX_CARDS = 5


def _board_json(client, headers, board_id):
    res = client.get(f'/api/boards/{board_id}', headers=headers)
    assert res.status_code == 200, res.get_data(as_text=True)
    return res.get_data(as_text=True)


def _read(client, world, auth, marker):
    """Return the text of every read surface, plus the analytics numbers."""
    admin = auth(world.admin)
    member = auth(world.member)
    search = client.get(f'/api/cards?q={marker}', headers=member)
    mine = client.get('/api/cards?assignee=me', headers=member)
    stats = client.get(f'/api/boards/{world.board.id}/analytics', headers=admin)
    assert (search.status_code, mine.status_code, stats.status_code) == (200, 200, 200)
    data = stats.get_json()['data']
    return {
        'board': _board_json(client, member, world.board.id),
        'search': search.get_data(as_text=True),
        'mine': mine.get_data(as_text=True),
        'cards_total': sum(c['count'] for c in data['cards_per_column']),
        'completed': data['completed_this_week'],
    }


def _counts(card_ids):
    comments = db.session.query(CardCommentEntity).filter(
        CardCommentEntity.card_id.in_(card_ids)).count()
    comment_ids = [c.id for c in db.session.query(CardCommentEntity).filter(
        CardCommentEntity.card_id.in_(card_ids))]
    notes = db.session.query(NotificationEntity).filter(
        NotificationEntity.comment_id.in_(comment_ids)).count() if comment_ids else 0
    events = db.session.query(ActivityEventEntity).filter(
        ActivityEventEntity.entity_id.in_(card_ids)).count()
    return comments, notes, events


def _make_cards(rng, factory, world, marker, order):
    cards = []
    for _ in range(rng.randint(1, MAX_CARDS)):
        order += 1024.0
        in_done = rng.random() < 0.5
        card = factory.card(
            world.done if in_done else world.todo, world.member, order=order,
            title=f'Card {marker}', assignee_id=world.member.id,
            completed_at=utc_now() if in_done else None)
        for _ in range(rng.randint(0, 3)):
            comment = factory.comment(card, world.member, content=f'c {marker}')
            if rng.random() < 0.7:
                factory.session.add(NotificationEntity(
                    recipient_id=world.admin.id, type='mention', message=marker,
                    comment_id=comment.id))
        for _ in range(rng.randint(0, 2)):
            record_card_activity(world.board.id, world.member.id, 'card_updated', card.id)
        cards.append(card)
    factory.session.commit()
    return cards, order


def _assert_hidden(cards, victim_ids, after, label):
    for card in cards:
        row = db.session.get(CardEntity, card.id)
        deleted = card.id in victim_ids
        assert (row.deleted_at is not None) == deleted, f'{label} deleted_at wrong'
        for surface in ('board', 'search', 'mine'):
            present = str(card.id) in after[surface]
            assert present != deleted, f'{label} surface={surface} card={card.id} {present}'


def test_soft_delete_retains_rows_and_hides_cards_from_every_read(client, factory, world, auth):
    rng = random.Random(SEED)
    order = 1024.0
    for i in range(ITERATIONS):
        label = f'seed={SEED} iteration={i}'
        marker = f'sd{rng.randrange(10**9):09d}x{i}'
        cards, order = _make_cards(rng, factory, world, marker, order)
        ids = [c.id for c in cards]
        victims = rng.sample(cards, rng.randint(1, len(cards)))
        done_victims = sum(1 for c in victims if c.completed_at is not None)
        before = _read(client, world, auth, marker)
        rows_before = _counts(ids)
        for card in cards:
            assert str(card.id) in before['board'], f'{label} Card missing before the delete'

        for card in victims:
            svc.delete_card_service(card.id, world.admin.id)
        db.session.expire_all()

        after = _read(client, world, auth, marker)
        rows_after = _counts(ids)
        assert rows_after[:2] == rows_before[:2], f'{label} Comment or Notification removed'
        assert rows_after[2] >= rows_before[2], f'{label} Activity_Event row removed'
        _assert_hidden(cards, {c.id for c in victims}, after, label)
        assert after['cards_total'] == before['cards_total'] - len(victims), label
        assert after['completed'] == before['completed'] - done_victims, label


ORDER_SEED = 20_130_030
ORDER_ITERATIONS = 100
OPS_PER_ITERATION = 12


def _active_orders(model, **filters):
    rows = db.session.query(model).filter_by(**filters).filter(
        model.deleted_at.is_(None)).all()
    return sorted(((r.order, str(r.id)) for r in rows))


def _assert_order_invariant(world, label):
    """Active orders are positive, pairwise distinct, strictly increasing (R26.7, R26.8)."""
    db.session.expire_all()
    groups = [_active_orders(BoardColumnEntity, board_id=world.board.id)]
    for col in db.session.query(BoardColumnEntity).filter_by(
            board_id=world.board.id).filter(BoardColumnEntity.deleted_at.is_(None)):
        groups.append(_active_orders(CardEntity, column_id=col.id))
    for group in groups:
        values = [o for o, _ in group]
        assert all(v > 0 for v in values), f'{label} non-positive order {values}'
        assert all(a < b for a, b in zip(values, values[1:])), f'{label} not increasing {values}'


def _pick_order(rng, siblings):
    """A random target order: beyond the ends, between neighbours, or a tiny gap (rebalance)."""
    values = sorted(siblings)
    if not values:
        return 1024.0 * rng.randint(1, 5)
    kind = rng.random()
    if kind < 0.2:
        return values[-1] + 1024.0
    if kind < 0.3:
        return values[0] / 2
    base = rng.choice(values)
    if kind < 0.55:
        return base + rng.choice((1e-7, 1e-9, 5e-7))
    if kind < 0.65:
        return base  # exact duplicate, expected to conflict
    upper = [v for v in values if v > base]
    return (base + upper[0]) / 2 if upper else base + 1024.0


def _try_reorder_or_move(call, label):
    try:
        return call()
    except OrderConflictError:
        return None
    finally:
        db.session.rollback()


def _random_op(rng, factory, world, label, counter):
    columns = db.session.query(BoardColumnEntity).filter_by(
        board_id=world.board.id).filter(BoardColumnEntity.deleted_at.is_(None)).all()
    cards = db.session.query(CardEntity).filter(
        CardEntity.column_id.in_([c.id for c in columns]),
        CardEntity.deleted_at.is_(None)).all() if columns else []
    op = rng.choice(('create_col', 'create_card', 'move', 'move', 'reorder', 'reorder',
                     'delete_card', 'delete_col'))
    counter[0] += 1
    n = counter[0]
    if op == 'create_col' or not columns:
        col_svc.create_column_service(world.board.id, {'name': f'C{n}'}, world.admin.id)
    elif op == 'create_card':
        svc.create_card_service(rng.choice(columns).id, {'title': f'K{n}'}, world.member.id)
    elif op == 'move' and cards:
        card = rng.choice(cards)
        target = rng.choice(columns)
        sib = [c.order for c in cards if c.column_id == target.id and c.id != card.id]
        data = {'column_id': target.id, 'order': _pick_order(rng, sib)}
        _try_reorder_or_move(lambda: svc.move_card_service(card.id, data, world.member.id), label)
    elif op == 'reorder':
        col = rng.choice(columns)
        sib = [c.order for c in columns if c.id != col.id]
        data = {'column_id': col.id, 'order': _pick_order(rng, sib)}
        _try_reorder_or_move(
            lambda: col_svc.reorder_column_service(world.board.id, data, world.admin.id), label)
    elif op == 'delete_card' and cards:
        svc.delete_card_service(rng.choice(cards).id, world.admin.id)
    elif op == 'delete_col' and len(columns) > 1:
        col_svc.delete_column_service(rng.choice(columns).id, world.admin.id)
    db.session.expire_all()


def test_active_order_stays_unique_increasing_and_positive(factory, world):
    rng = random.Random(ORDER_SEED)
    counter = [0]
    for i in range(ORDER_ITERATIONS):
        label = f'seed={ORDER_SEED} iteration={i}'
        _assert_order_invariant(world, label)
        for step in range(OPS_PER_ITERATION):
            _random_op(rng, factory, world, f'{label} step={step}', counter)
            _assert_order_invariant(world, f'{label} step={step}')


ROUNDTRIP_SEED = 20_130_031
ROUNDTRIP_ITERATIONS = 100


def _sequence(column_id):
    db.session.expire_all()
    rows = db.session.query(CardEntity).filter_by(
        column_id=column_id).filter(CardEntity.deleted_at.is_(None)).all()
    return [str(c.id) for c in sorted(rows, key=lambda c: (c.order, str(c.id)))]


def _seed_column(rng, factory, world, column, prefix):
    cards = []
    for k in range(rng.randint(0, MAX_CARDS)):
        cards.append(factory.card(column, world.member, order=1024.0 * (k + 1),
                                  title=f'{prefix}{k}'))
    factory.session.commit()
    return cards


def test_move_and_move_back_restores_both_sequences(factory, world):
    rng = random.Random(ROUNDTRIP_SEED)
    for i in range(ROUNDTRIP_ITERATIONS):
        label = f'seed={ROUNDTRIP_SEED} iteration={i}'
        for col in (world.todo, world.done):
            for old in db.session.query(CardEntity).filter_by(column_id=col.id):
                db.session.delete(old)
        db.session.commit()
        src, dst = (world.todo, world.done) if rng.random() < 0.5 else (world.done, world.todo)
        src_cards = _seed_column(rng, factory, world, src, f's{i}-')
        _seed_column(rng, factory, world, dst, f'd{i}-')
        if not src_cards:
            src_cards = [factory.card(src, world.member, order=1024.0, title=f'x{i}')]
            factory.session.commit()
        card = rng.choice(src_cards)
        original_order = card.order
        before_src, before_dst = _sequence(src.id), _sequence(dst.id)
        siblings = [c.order for c in db.session.query(CardEntity).filter_by(
            column_id=dst.id).filter(CardEntity.deleted_at.is_(None))]
        target = _pick_order(rng, siblings)
        while target in siblings:
            target = _pick_order(rng, siblings)

        svc.move_card_service(card.id, {'column_id': dst.id, 'order': target}, world.member.id)
        assert str(card.id) in _sequence(dst.id), f'{label} Card not in target'
        svc.move_card_service(
            card.id, {'column_id': src.id, 'order': original_order}, world.member.id)

        assert _sequence(src.id) == before_src, f'{label} source sequence changed'
        assert _sequence(dst.id) == before_dst, f'{label} target sequence changed'


IDEMPOTENCE_SEED = 20_130_032
IDEMPOTENCE_ITERATIONS = 100


def _board_state(world):
    """Per Column, the ordered (card id, deleted flag) list; raw order values are omitted."""
    db.session.expire_all()
    rows = db.session.query(CardEntity).join(
        BoardColumnEntity, CardEntity.column_id == BoardColumnEntity.id).filter(
        BoardColumnEntity.board_id == world.board.id).order_by(
        CardEntity.order, CardEntity.id).all()
    state = {}
    for c in rows:
        state.setdefault(str(c.column_id), []).append((str(c.id), c.deleted_at is not None))
    return state


def test_repeating_the_same_move_leaves_the_board_unchanged(factory, world):
    """Same Board state means the same Cards in the same Columns and sequence.

    Raw order values are not compared, since a rebalance may renumber them.
    """
    rng = random.Random(IDEMPOTENCE_SEED)
    for i in range(IDEMPOTENCE_ITERATIONS):
        label = f'seed={IDEMPOTENCE_SEED} iteration={i}'
        for col in (world.todo, world.done):
            for old in db.session.query(CardEntity).filter_by(column_id=col.id):
                db.session.delete(old)
        db.session.commit()
        cards = _seed_column(rng, factory, world, world.todo, f't{i}-')
        cards += _seed_column(rng, factory, world, world.done, f'd{i}-')
        if not cards:
            cards = [factory.card(world.todo, world.member, order=1024.0, title=f'x{i}')]
            factory.session.commit()
        card = rng.choice(cards)
        target_col = rng.choice((world.todo, world.done))
        siblings = [c.order for c in db.session.query(CardEntity).filter_by(
            column_id=target_col.id).filter(
            CardEntity.deleted_at.is_(None), CardEntity.id != card.id)]
        data = {'column_id': target_col.id, 'order': _pick_order(rng, siblings)}
        while data['order'] in siblings:
            data['order'] = _pick_order(rng, siblings)

        svc.move_card_service(card.id, dict(data), world.member.id)
        once = _board_state(world)
        svc.move_card_service(card.id, dict(data), world.member.id)
        twice = _board_state(world)

        assert twice == once, f'{label} second identical move changed the Board {data}'


COUNT_SEED = 20_130_033
COUNT_ITERATIONS = 100


def _active_board_count(world):
    db.session.expire_all()
    return db.session.query(CardEntity).join(
        BoardColumnEntity, CardEntity.column_id == BoardColumnEntity.id).filter(
        BoardColumnEntity.board_id == world.board.id,
        CardEntity.deleted_at.is_(None)).count()


def _orders_by_card(world):
    db.session.expire_all()
    rows = db.session.query(CardEntity).join(
        BoardColumnEntity, CardEntity.column_id == BoardColumnEntity.id).filter(
        BoardColumnEntity.board_id == world.board.id,
        CardEntity.deleted_at.is_(None)).all()
    return {str(c.id): c.order for c in rows}


def test_card_count_is_unchanged_by_moves_including_conflicts_and_rebalances(factory, world):
    rng = random.Random(COUNT_SEED)
    conflicts = rebalances = 0
    for i in range(COUNT_ITERATIONS):
        label = f'seed={COUNT_SEED} iteration={i}'
        for col in (world.todo, world.done):
            for old in db.session.query(CardEntity).filter_by(column_id=col.id):
                db.session.delete(old)
        db.session.commit()
        cards = _seed_column(rng, factory, world, world.todo, f't{i}-')
        cards += _seed_column(rng, factory, world, world.done, f'd{i}-')
        if not cards:
            cards = [factory.card(world.todo, world.member, order=1024.0, title=f'x{i}')]
            factory.session.commit()
        for step in range(rng.randint(1, 6)):
            card = rng.choice(cards)
            target = rng.choice((world.todo, world.done))
            sib = [c.order for c in db.session.query(CardEntity).filter_by(
                column_id=target.id).filter(
                CardEntity.deleted_at.is_(None), CardEntity.id != card.id)]
            data = {'column_id': target.id, 'order': _pick_order(rng, sib)}
            total = _active_board_count(world)
            orders = _orders_by_card(world)
            conflicted = _try_reorder_or_move(
                lambda: svc.move_card_service(card.id, data, world.member.id) and False,
                label)
            if conflicted is None:
                conflicts += 1
            after = _orders_by_card(world)
            moved_id = str(card.id)
            if any(orders[k] != after[k] for k in orders if k != moved_id and k in after):
                rebalances += 1
            assert _active_board_count(world) == total, \
                f'{label} step={step} count changed by move {data}'
            assert set(after) == set(orders), f'{label} step={step} Card set changed'
    assert conflicts > 0, f'seed={COUNT_SEED} no 409 move was exercised'
    assert rebalances > 0, f'seed={COUNT_SEED} no rebalancing move was exercised'


# Property 9: Search soundness, completeness, and idempotence (T-35); Validates: R10.6-R10.8.
SEARCH_SEED = 20_130_035
SEARCH_ITERATIONS = 100
SEARCH_ALPHABET = 'aAbBxX%_\\ -1'
TERMS_PER_ITERATION = 4


def _random_title(rng):
    title = ''.join(rng.choice(SEARCH_ALPHABET) for _ in range(rng.randint(1, 12))).strip()
    return title or 'a'


def _random_term(rng, titles):
    """A swapped-case substring of a title, or a random string; stripped, 1 to 100 chars."""
    for _ in range(10):
        if rng.random() < 0.7:
            src = rng.choice(titles)
            i = rng.randrange(len(src))
            term = src[i:i + rng.randint(1, 4)]
            term = ''.join(ch.swapcase() if rng.random() < 0.5 else ch for ch in term)
        else:
            term = ''.join(rng.choice(SEARCH_ALPHABET) for _ in range(rng.randint(1, 3)))
        term = term.strip()
        if term:
            return term
    return 'a'


def _clear_cards(*columns):
    for col in columns:
        for old in db.session.query(CardEntity).filter_by(column_id=col.id):
            db.session.delete(old)
    db.session.commit()


def test_search_returns_exactly_accessible_matching_cards_and_is_idempotent(factory, world):
    rng = random.Random(SEARCH_SEED)
    for i in range(SEARCH_ITERATIONS):
        label = f'seed={SEARCH_SEED} iteration={i}'
        _clear_cards(world.todo, world.done, world.col_b)
        expected_pool = {}  # card id -> title, accessible and not deleted
        titles = []
        for k in range(rng.randint(3, 10)):
            title = _random_title(rng)
            titles.append(title)
            kind = rng.random()
            column = rng.choice((world.todo, world.done)) if kind < 0.8 else world.col_b
            deleted = utc_now() if rng.random() < 0.25 else None
            card = factory.card(column, world.member, order=1024.0 * (k + 1), title=title,
                                deleted_at=deleted)
            factory.session.flush()
            if column is not world.col_b and deleted is None:
                expected_pool[str(card.id)] = title
        factory.session.commit()

        for _ in range(TERMS_PER_ITERATION):
            term = _random_term(rng, titles)
            expected = {cid for cid, t in expected_pool.items() if term.lower() in t.lower()}
            first = svc.list_cards_service(world.member.id, {'q': term})
            second = svc.list_cards_service(world.member.id, {'q': term})
            got = {str(item['id']) for item in first}
            msg = f'{label} term={term!r}'
            assert got == expected, f'{msg} got={got} expected={expected}'
            assert len(first) == len(got), f'{msg} duplicate results'
            assert {str(x['id']) for x in second} == got, f'{msg} repeat differs'
            for item in first:
                assert term.lower() in item['title'].lower(), f'{msg} unsound {item["title"]!r}'
