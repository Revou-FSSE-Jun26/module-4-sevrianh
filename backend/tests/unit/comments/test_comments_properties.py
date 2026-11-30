"""Property 12: Create/read round trip for Cards, Comments, and serialization (T-44).

Validates: Requirements 6.12, 8.17, 16.5.

No property-testing library is allowed (TC-02, TC-03): a seeded random loop over plain pytest,
with the seed printed in every failure message. Everything goes through the HTTP API.
"""
import random

from app.models import NotificationEntity

SEED = 20_130_044
ITERATIONS = 100

CARD_KEYS = {
    'id', 'title', 'description', 'order', 'column_id', 'assignee_id', 'assignee',
    'created_by_id', 'completed_at', 'created_at', 'updated_at',
}
COMMENT_KEYS = {
    'id', 'card_id', 'parent_id', 'author_id', 'content', 'is_deleted', 'created_at',
    'updated_at',
}
NOTIFICATION_KEYS = {
    'id', 'type', 'message', 'is_read', 'created_at', 'comment_id', 'card_id', 'board_id',
}
COLUMN_KEYS = {'id', 'name', 'order', 'is_done', 'cards'}
BOARD_KEYS = {'id', 'name', 'team_id', 'created_at', 'columns'}
ASSIGNEE_KEYS = {'id', 'name', 'username'}

PADDING = (' ', '\t', '\n', '  ', '\u00a0', '\u3000')
# Printable pieces only: ASCII, accents, Greek, CJK, emoji, and a combining mark.
ALPHABET = (
    'abcXYZ019 .,-_\'"<>&%'
    'éüñçÅøß' 'αβγΩ' '日本語中文' '😀🚀' 'e\u0301'
)


def _text(rng, length):
    return ''.join(rng.choice(ALPHABET) for _ in range(length))


def _title(rng):
    """Valid title: 1-200 characters after trimming, optionally padded with whitespace."""
    length = rng.choice((1, 200, rng.randint(1, 200)))
    core = _text(rng, length).strip() or 'a'
    core = core[:200].strip() or 'a'
    lead = rng.choice(PADDING) * rng.randint(0, 2)
    padded = lead + core + rng.choice(PADDING) * rng.randint(0, 2)
    return padded, core


def _description(rng):
    kind = rng.random()
    if kind < 0.2:
        return None
    if kind < 0.3:
        return ''
    if kind < 0.4:
        return _text(rng, 5000)
    return _text(rng, rng.randint(1, 300))


def _content(rng, limit=2000):
    """Valid content: not blank, up to 2000 characters, stored as sent (no trimming)."""
    length = rng.choice((1, limit, rng.randint(1, limit)))
    text = _text(rng, length)
    if not text.strip():
        text = 'a'
    return text


def _board(client, headers, board_id, label):
    res = client.get(f'/api/boards/{board_id}', headers=headers)
    assert res.status_code == 200, f'{label} {res.get_data(as_text=True)}'
    return res.get_json()['data']


def test_card_create_read_round_trip_and_serialization(client, world, auth):
    rng = random.Random(SEED)
    headers = auth(world.member)
    column_id = str(world.card.column_id)
    for i in range(ITERATIONS):
        label = f'seed={SEED} iteration={i}'
        padded, title = _title(rng)
        body = {'title': padded}
        description = _description(rng)
        if rng.random() < 0.9:
            body['description'] = description
        else:
            description = None
        assignee = rng.choice((None, str(world.member.id), str(world.member2.id)))
        if assignee is not None or rng.random() < 0.5:
            body['assignee_id'] = assignee

        res = client.post(f'/api/columns/{column_id}/cards', json=body, headers=headers)
        assert res.status_code == 201, f'{label} {body!r} {res.get_data(as_text=True)}'
        created = res.get_json()['data']
        assert set(created) == CARD_KEYS, f'{label} create keys {set(created) ^ CARD_KEYS}'

        board = _board(client, headers, world.board.id, label)
        assert set(board) == BOARD_KEYS, label
        for column in board['columns']:
            assert set(column) == COLUMN_KEYS, label
        read = {c['id']: c for col in board['columns'] for c in col['cards']}[created['id']]
        assert set(read) == CARD_KEYS, f'{label} read keys'
        assert read == created, f'{label} created vs read differ'
        assert read['title'] == title, f'{label} title {read["title"]!r} != {title!r}'
        assert read['description'] == description, f'{label} description'
        assert read['assignee_id'] == assignee, f'{label} assignee_id'
        assert read['column_id'] == column_id, label
        assert read['created_by_id'] == str(world.member.id), label
        if assignee is None:
            assert read['assignee'] is None, label
        else:
            assert set(read['assignee']) == ASSIGNEE_KEYS, label
            assert read['assignee']['id'] == assignee, label


def _create_comment(client, headers, card_id, body, label):
    res = client.post(f'/api/cards/{card_id}/comments', json=body, headers=headers)
    assert res.status_code == 201, f'{label} {res.get_data(as_text=True)[:200]}'
    return res.get_json()['data']


def _listed(client, headers, card_id, label):
    res = client.get(f'/api/cards/{card_id}/comments', headers=headers)
    assert res.status_code == 200, label
    return {c['id']: c for c in res.get_json()['data']}


def test_comment_create_read_round_trip_and_serialization(client, world, auth):
    rng = random.Random(SEED + 1)
    headers = auth(world.member)
    card_id = str(world.card.id)
    known = []
    for i in range(ITERATIONS):
        label = f'seed={SEED + 1} iteration={i}'
        content = _content(rng)
        if rng.random() < 0.3:
            content = rng.choice(PADDING) + content[:1999]  # padding is kept, never trimmed
        author = rng.choice((world.member, world.member2, world.admin))
        parent = rng.choice(known) if known and rng.random() < 0.5 else None
        body = {'content': content}
        if parent is not None:
            body['parent_id'] = parent
        elif rng.random() < 0.5:
            body['parent_id'] = None

        created = _create_comment(client, auth(author), card_id, body, label)
        assert set(created) == COMMENT_KEYS, f'{label} keys {set(created) ^ COMMENT_KEYS}'
        known.append(created['id'])

        read = _listed(client, headers, card_id, label)[created['id']]
        assert set(read) == COMMENT_KEYS, f'{label} read keys'
        assert read == created, f'{label} created vs read differ'
        assert read['content'] == content, f'{label} content changed'
        assert read['author_id'] == str(author.id), f'{label} author_id'
        assert read['parent_id'] == parent, f'{label} parent_id'
        assert read['card_id'] == card_id, label
        assert read['is_deleted'] is False, label


def test_notification_serialization_round_trip(client, world, auth, db_session):
    rng = random.Random(SEED + 2)
    for i in range(ITERATIONS):
        label = f'seed={SEED + 2} iteration={i}'
        content = f'@cm_member2 {_content(rng, 1900)}'
        created = _create_comment(
            client, auth(world.member), str(world.card.id), {'content': content}, label)

        res = client.get('/api/notifications?per_page=50', headers=auth(world.member2))
        assert res.status_code == 200, label
        page = res.get_json()['data']
        assert set(page) == {'items', 'page', 'per_page', 'total', 'total_pages',
                             'unread_count'}, label
        match = [n for n in page['items'] if n['comment_id'] == created['id']]
        assert len(match) == 1, f'{label} expected one mention notification'
        note = match[0]
        assert set(note) == NOTIFICATION_KEYS, f'{label} keys {set(note) ^ NOTIFICATION_KEYS}'
        assert note['type'] == 'mention' and note['is_read'] is False, label
        assert note['card_id'] == str(world.card.id), label
        assert note['board_id'] == str(world.board.id), label
        row = db_session.get(NotificationEntity, note['id'])
        assert str(row.comment_id) == note['comment_id'], label
        assert str(row.recipient_id) == str(world.member2.id), label
        # Serialize -> read again: the same notification returns identical JSON.
        again = client.get('/api/notifications?per_page=50', headers=auth(world.member2))
        again_note = [n for n in again.get_json()['data']['items'] if n['id'] == note['id']]
        assert again_note == [note], f'{label} notification differs on re-read'
