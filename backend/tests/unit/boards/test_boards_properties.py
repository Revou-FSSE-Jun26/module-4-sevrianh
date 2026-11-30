"""Property 7: Access Resolution Table totality (T-12).

Validates: Requirements 3.1 to 3.14.

No property-testing library is allowed (TC-02), so the property is checked twice with plain
pytest: exhaustively over the finite input space, and with a seeded random loop (fixed seed,
printed in every failure message). The expected result comes from an independent oracle that
encodes the eight steps of BE-08 with mutually exclusive predicates.
"""
import itertools
import random
import secrets
import uuid
from datetime import timedelta

import pytest
from flask import Blueprint
from flask_jwt_extended import create_access_token

from app import create_app
from app.models import InviteLinkEntity
from app.utils.auth import INVITE_TOKEN_HEADER, board_access_required, hash_invite_token
from app.utils.responses import success
from app.utils.time import utc_now

SEED = 20240607
ITERATIONS = 150
GENERIC = 'Not found or access denied'
AUTH = 'Authentication required'

JWT_STATES = ('absent', 'expired', 'malformed', 'ghost', 'admin', 'member', 'outsider')
TOKEN_STATES = ('absent', 'empty', 'garbage', 'this_board', 'other_board', 'revoked')
TARGETS = ('board_a', 'board_b', 'deleted_board', 'missing_board',
           'card_a', 'deleted_card', 'missing_card')
BAD_JWT = ('expired', 'malformed', 'ghost')


@pytest.fixture(scope='module')
def guard_app():
    flask_app = create_app()
    flask_app.config.update(TESTING=True)
    bp = Blueprint('guard_prop', __name__, url_prefix='/api/_p')

    @bp.route('/boards/<board_id>', methods=['GET'])
    @board_access_required(allow_guest_read=True)
    def board_route(access, board_id):
        return success({'role': access.role})

    @bp.route('/cards/<card_id>/comments', methods=['GET'])
    @board_access_required(allow_guest_read=True)
    def card_route(access, card_id):
        return success({'role': access.role})

    flask_app.register_blueprint(bp)
    return flask_app


@pytest.fixture()
def arena(guard_app, factory, db_session):
    admin, member, outsider = factory.user(), factory.user(), factory.user()
    team = factory.team(owner=admin)
    factory.membership(team, admin, 'admin')
    factory.membership(team, member, 'member')
    board_a = factory.board(team)
    board_b = factory.board(factory.team())
    deleted_board = factory.board(team, deleted_at=utc_now())
    column = factory.column(board_a)
    card_a = factory.card(column, created_by=admin, order=1024.0)
    deleted_card = factory.card(column, created_by=admin, order=2048.0, deleted_at=utc_now())

    def link(board, revoked=False):
        raw = secrets.token_urlsafe(32)
        factory.session.add(InviteLinkEntity(
            board_id=board.id, created_by_id=admin.id, token_hash=hash_invite_token(raw),
            revoked_at=utc_now() if revoked else None))
        return raw

    data = {
        'users': {'admin': admin, 'member': member, 'outsider': outsider},
        'urls': {
            'board_a': f'/api/_p/boards/{board_a.id}',
            'board_b': f'/api/_p/boards/{board_b.id}',
            'deleted_board': f'/api/_p/boards/{deleted_board.id}',
            'missing_board': f'/api/_p/boards/{uuid.uuid4()}',
            'card_a': f'/api/_p/cards/{card_a.id}/comments',
            'deleted_card': f'/api/_p/cards/{deleted_card.id}/comments',
            'missing_card': f'/api/_p/cards/{uuid.uuid4()}/comments',
        },
        'tokens': {'a': link(board_a), 'b': link(board_b), 'revoked': link(board_a, True)},
    }
    db_session.commit()
    return data


def _headers(guard_app, arena, jwt, token, target):
    headers = {}
    with guard_app.app_context():
        users = arena['users']
        if jwt in users:
            headers['Authorization'] = f'Bearer {create_access_token(identity=str(users[jwt].id))}'
        elif jwt == 'expired':
            headers['Authorization'] = 'Bearer ' + create_access_token(
                identity=str(users['member'].id), expires_delta=timedelta(seconds=-30))
        elif jwt == 'malformed':
            headers['Authorization'] = 'Bearer not.a.jwt'
        elif jwt == 'ghost':
            headers['Authorization'] = 'Bearer ' + create_access_token(identity=str(uuid.uuid4()))
    on_board_a = target in ('board_a', 'card_a')
    raw = {
        'absent': None, 'empty': '', 'garbage': 'garbage', 'revoked': arena['tokens']['revoked'],
        'this_board': arena['tokens']['a' if on_board_a else 'b'],
        'other_board': arena['tokens']['b' if on_board_a else 'a'],
    }[token]
    if raw is not None:
        headers[INVITE_TOKEN_HEADER] = raw
    return headers


def oracle(jwt, token, target):
    """Return (step, status, error, role) from mutually exclusive step predicates (BE-08)."""
    exists = target in ('board_a', 'board_b', 'card_a')
    is_member = jwt in ('admin', 'member') and target in ('board_a', 'card_a')
    valid_jwt = jwt in ('admin', 'member', 'outsider')
    non_member_or_anon = not is_member and jwt not in BAD_JWT
    steps = {
        1: jwt in BAD_JWT,
        2: jwt == 'absent' and token == 'absent',
        3: jwt not in BAD_JWT and not (jwt == 'absent' and token == 'absent') and not exists,
        4: exists and is_member,
        5: exists and valid_jwt and not is_member and token == 'absent',
        6: exists and non_member_or_anon and token in ('empty', 'garbage', 'revoked'),
        7: exists and non_member_or_anon and token == 'this_board',
        8: exists and non_member_or_anon and token == 'other_board',
    }
    matched = [n for n, hit in steps.items() if hit]
    assert len(matched) == 1, f'steps {matched} match for {(jwt, token, target)}'
    step = matched[0]
    result = {
        1: (401, AUTH, None), 2: (401, AUTH, None), 3: (404, GENERIC, None),
        4: (200, None, jwt), 5: (403, GENERIC, None), 6: (404, 'Not found', None),
        7: (200, None, 'guest'), 8: (403, GENERIC, None),
    }[step]
    return (step, *result)


def _assert_case(client, guard_app, arena, case, label):
    jwt, token, target = case
    step, status, error, role = oracle(jwt, token, target)
    resp = client.get(arena['urls'][target],
                      headers=_headers(guard_app, arena, jwt, token, target))
    body = resp.get_json()
    msg = f'{label} case={case} expected step {step}, got {resp.status_code} {body}'
    assert resp.status_code == status, msg
    if status == 200:
        assert body == {'data': {'role': role}}, msg
    else:
        assert body == {'error': error}, msg


def test_every_input_combination_matches_exactly_one_step():
    """Oracle self-check: the 7 x 6 x 7 input space is covered by exactly one step each."""
    seen = {oracle(*case)[0] for case in itertools.product(JWT_STATES, TOKEN_STATES, TARGETS)}
    assert seen == {1, 2, 3, 4, 5, 6, 7, 8}


def test_access_table_is_total_over_the_whole_input_space(guard_app, arena, db_session):
    client = guard_app.test_client()
    for case in itertools.product(JWT_STATES, TOKEN_STATES, TARGETS):
        _assert_case(client, guard_app, arena, case, 'exhaustive')


def test_access_table_seeded_random_cases_are_deterministic(guard_app, arena, db_session):
    rng = random.Random(SEED)
    client = guard_app.test_client()
    for i in range(ITERATIONS):
        case = (rng.choice(JWT_STATES), rng.choice(TOKEN_STATES), rng.choice(TARGETS))
        label = f'seed={SEED} iteration={i}'
        _assert_case(client, guard_app, arena, case, label)
        _assert_case(client, guard_app, arena, case, label + ' repeat')


# ---- Property 11: At-least-one-Admin invariant (T-20) -----------------------------------------
# Validates: Requirements 12.10

ADMIN_SEED = 11_120_010
ADMIN_ITERATIONS = 100
ADMIN_MAX_OPS = 12
POOL_SIZE = 5


def _team_roles(team_id):
    from app.extensions import db
    from app.models import TeamMembershipEntity
    rows = db.session.query(TeamMembershipEntity).filter_by(team_id=team_id).all()
    return {row.user_id: row.role for row in rows}


def test_team_always_keeps_at_least_one_admin(client, factory, auth):
    rng = random.Random(ADMIN_SEED)
    for i in range(ADMIN_ITERATIONS):
        pool = [factory.user() for _ in range(POOL_SIZE)]
        team = factory.team(owner=pool[0])
        board = factory.board(team)
        factory.membership(team, pool[0], 'admin')
        for user in pool[1:rng.randint(1, POOL_SIZE)]:
            factory.membership(team, user, rng.choice(('admin', 'member')))
        factory.session.commit()
        base = f'/api/boards/{board.id}/members'

        for step in range(rng.randint(1, ADMIN_MAX_OPS)):
            label = f'seed={ADMIN_SEED} iteration={i} step={step}'
            roles = _team_roles(team.id)
            admins = [uid for uid, role in roles.items() if role == 'admin']
            assert admins, f'{label} Team has no Admin before the step'
            actor_id = rng.choice(admins)
            actor = next(u for u in pool if u.id == actor_id)
            target = rng.choice(pool)
            op = rng.choice(('demote', 'promote', 'remove', 'add'))
            headers = auth(actor)
            sole_admin_target = admins == [target.id]
            if op == 'demote':
                res = client.patch(f'{base}/{target.id}', json={'role': 'member'}, headers=headers)
                expected = 404 if target.id not in roles else (409 if sole_admin_target else 200)
            elif op == 'promote':
                res = client.patch(f'{base}/{target.id}', json={'role': 'admin'}, headers=headers)
                expected = 404 if target.id not in roles else 200
            elif op == 'remove':
                res = client.delete(f'{base}/{target.id}', headers=headers)
                expected = 404 if target.id not in roles else (409 if sole_admin_target else 200)
            else:
                res = client.post(base, json={'email': target.email,
                                              'role': rng.choice(('admin', 'member'))},
                                  headers=headers)
                expected = 409 if target.id in roles else 201
            msg = f'{label} op={op} target_is_sole_admin={sole_admin_target} body={res.get_json()}'
            assert res.status_code == expected, msg
            after = _team_roles(team.id)
            assert 'admin' in after.values(), f'{msg} Team has no Admin after the step'


# ---- Property 5: Role monotonicity and determinism (T-23) -------------------------------------
# Validates: Requirements 2.10, 2.11
# Evaluates every action of the boards cells of the Requirement 2 table (ACTIONS of
# test_permission_matrix) for Guest, Member and Admin. A decision is "allowed" for a 2xx status.

ROLE_SEED = 20_100_023
ROLE_ITERATIONS = 120
ROLE_ORDER = ('guest', 'member', 'admin')
READ_ONLY_ACTIONS = ('view_board', 'list_members')


def _role_env(client, world, auth):
    from test_permission_matrix import ACTIONS
    created = client.post(f'/api/boards/{world.board.id}/invite-links',
                          headers=auth(world.admin)).get_json()['data']
    ids = {'board': world.board.id, 'other': world.other_member.id, 'link': created['id']}
    headers = {'admin': auth(world.admin), 'member': auth(world.member),
               'guest': {'X-Invite-Token': created['token']}}

    def allowed(action, role):
        method, path, body = ACTIONS[action]
        kwargs = {'headers': headers[role]}
        if body is not None:
            kwargs['json'] = body
        return 200 <= getattr(client, method)(path.format(**ids), **kwargs).status_code < 300

    return allowed


def _all_actions():
    from test_permission_matrix import ACTIONS
    return sorted(ACTIONS)


@pytest.mark.parametrize('action', _all_actions())
def test_role_monotonicity_for_every_action(client, world, auth, action):
    allowed = _role_env(client, world, auth)
    # Admin last: its allowed mutations change the data the lower roles are evaluated on.
    decisions = {role: allowed(action, role) for role in ROLE_ORDER}
    msg = f'action={action} decisions={decisions}'
    for lower, higher in zip(ROLE_ORDER, ROLE_ORDER[1:]):
        assert not decisions[lower] or decisions[higher], f'{msg} {lower} allowed, {higher} denied'


def test_role_decisions_are_deterministic_on_unchanged_data(client, world, auth):
    allowed = _role_env(client, world, auth)
    actions = _all_actions()
    stable = [(a, r) for a in actions for r in ROLE_ORDER
              if r != 'admin' or a in READ_ONLY_ACTIONS]
    first = {pair: allowed(*pair) for pair in stable}
    rng = random.Random(ROLE_SEED)
    for i in range(ROLE_ITERATIONS):
        pair = rng.choice(stable)
        assert allowed(*pair) == first[pair], (
            f'seed={ROLE_SEED} iteration={i} pair={pair} decision changed on unchanged data')


# ---- Property 6: Board isolation (T-24) -------------------------------------------------------
# Validates: Requirements 1.4
# Team B holds Columns, Cards, Comments, a Notification and Activity_Events, all carrying a
# unique marker string. A user with no membership of Team B and no Invite Link for Board B must
# never receive the marker or any id of Board B data, through every route that can reach it.

ISO_SEED = 20_100_024
ISO_ITERATIONS = 100


def _build_foreign_board(factory, outsider, marker):
    """Create Board B data with `marker` in every text field; return ids and request targets."""
    from app.models import ActivityEventEntity, NotificationEntity
    admin_b, member_b = factory.user(), factory.user()
    team_b = factory.team(owner=admin_b)
    factory.membership(team_b, admin_b, 'admin')
    factory.membership(team_b, member_b, 'member')
    board_b = factory.board(team_b, name=f'Board {marker}')
    column_b = factory.column(board_b, name=f'Column {marker}')
    card_b = factory.card(column_b, created_by=admin_b, title=f'Card {marker} shared')
    # Former member case: the outsider is still the stored assignee of a Board B Card.
    assigned_b = factory.card(column_b, created_by=admin_b, order=2048.0,
                              title=f'Assigned {marker} shared', assignee_id=outsider.id)
    comment_b = factory.comment(card_b, member_b, content=f'Comment {marker}')
    note_b = factory.session.merge(NotificationEntity(
        recipient_id=member_b.id, comment_id=comment_b.id, type='mention',
        message=f'Mention {marker}'))
    factory.session.add(ActivityEventEntity(
        board_id=board_b.id, actor_id=member_b.id, event_type='comment_added',
        entity_type='comment', entity_id=comment_b.id))
    factory.session.flush()
    return {
        'board': board_b, 'column': column_b, 'cards': [card_b, assigned_b],
        'comment': comment_b, 'note': note_b,
        'ids': {str(x.id) for x in (board_b, column_b, card_b, assigned_b, comment_b, note_b)},
    }


def _own_data(factory, outsider):
    """The outsider's own Team A with one Card that also matches the shared search word."""
    team_a = factory.team(owner=outsider)
    factory.membership(team_a, outsider, 'admin')
    board_a = factory.board(team_a)
    card_a = factory.card(factory.column(board_a), created_by=outsider, title='Own shared card')
    return board_a, card_a


def _isolation_requests(b, marker):
    board_id, card_id = b['board'].id, b['cards'][0].id
    return [
        ('get', f'/api/boards/{board_id}', None),
        ('get', f'/api/boards/{board_id}/members', None),
        ('get', f'/api/boards/{board_id}/analytics', None),
        ('get', f'/api/cards/{card_id}/comments', None),
        ('post', f'/api/cards/{card_id}/comments', {'content': f'intrusion {marker}'}),
        ('patch', f'/api/cards/{card_id}', {'title': f'hijack {marker}'}),
        ('patch', f'/api/cards/{card_id}/position',
         {'column_id': str(b['column'].id), 'order': 5.0}),
        ('delete', f'/api/cards/{card_id}', None),
        ('post', f'/api/columns/{b["column"].id}/cards', {'title': f'intrusion {marker}'}),
        ('patch', f'/api/columns/{b["column"].id}', {'name': f'hijack {marker}'}),
        ('patch', f'/api/comments/{b["comment"].id}', {'content': f'hijack {marker}'}),
        ('patch', f'/api/notifications/{b["note"].id}/read', None),
        ('get', f'/api/cards?q={marker}', None),
        ('get', f'/api/cards?q={marker}&board_id={board_id}', None),
        ('get', f'/api/cards?q=shared&board_id={board_id}', None),
        ('get', '/api/cards?assignee=me', None),
        ('get', '/api/notifications', None),
    ]


def _assert_isolated(client, headers, b, marker, own_ids, label):
    for method, url, body in _isolation_requests(b, marker):
        kwargs = {'headers': headers}
        if body is not None:
            kwargs['json'] = body
        res = client.open(url, method=method.upper(), **kwargs)
        text = res.get_data(as_text=True)
        msg = f'{label} {method.upper()} {url} -> {res.status_code} {text}'
        assert res.status_code < 500, msg
        assert marker not in text, f'{msg} leaked the Board B marker'
        leaked = [i for i in b['ids'] if i in text]
        assert not leaked, f'{msg} leaked Board B ids {leaked}'
        if '/analytics' in url or '/members' in url or '/comments' in url or method != 'get':
            assert res.status_code in (400, 403, 404), f'{msg} a write or protected read passed'
        if url.startswith('/api/cards?') or url == '/api/notifications':
            if res.status_code == 200:
                data = res.get_json()['data']
                items = data if isinstance(data, list) else data.get('items', [])
                got = {str(item.get('id')) for item in items if isinstance(item, dict)}
                assert got <= own_ids, f'{msg} returned ids outside the requester data'


def _assert_board_b_unchanged(b, marker, label):
    from app.extensions import db
    from app.models import (BoardColumnEntity, CardCommentEntity, CardEntity, NotificationEntity)
    db.session.expire_all()
    card = db.session.get(CardEntity, b['cards'][0].id)
    assert card.title == f'Card {marker} shared', f'{label} Card changed'
    assert card.deleted_at is None, f'{label} Card deleted'
    assert db.session.get(BoardColumnEntity, b['column'].id).name == f'Column {marker}', label
    count = db.session.query(CardCommentEntity).filter_by(card_id=card.id).count()
    assert count == 1, f'{label} a Comment was written on Board B'
    assert db.session.get(NotificationEntity, b['note'].id).is_read is False, f'{label} read flag'


def test_board_isolation_exhaustive_over_outsider_kinds(client, factory, auth):
    for kind in ('has_own_team', 'no_team'):
        marker = f'isoexh{kind.replace("_", "")}'
        outsider = factory.user()
        own = _own_data(factory, outsider) if kind == 'has_own_team' else None
        b = _build_foreign_board(factory, outsider, marker)
        factory.session.commit()
        own_ids = {str(own[1].id)} if own else set()
        _assert_isolated(client, auth(outsider), b, marker, own_ids, f'kind={kind}')
        _assert_board_b_unchanged(b, marker, f'kind={kind}')


def test_board_isolation_seeded_random_data(client, factory, auth):
    rng = random.Random(ISO_SEED)
    for i in range(ISO_ITERATIONS):
        marker = f'iso{rng.randrange(10**9):09d}x{i}'
        label = f'seed={ISO_SEED} iteration={i} marker={marker}'
        outsider = factory.user()
        own = _own_data(factory, outsider) if rng.random() < 0.5 else None
        b = _build_foreign_board(factory, outsider, marker)
        factory.session.commit()
        own_ids = {str(own[1].id)} if own else set()
        _assert_isolated(client, auth(outsider), b, marker, own_ids, label)
        _assert_board_b_unchanged(b, marker, label)
