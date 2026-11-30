"""Property 16: Username normalization uniqueness (T-15).

Validates: Requirements 13.1, 13.3, 26.12.

No property-testing library is allowed (TC-02), so the property is checked with plain pytest:
a seeded random loop (fixed seed, printed in every failure message) plus one exhaustive
case-variant enumeration. Each input goes through RegisterSchema (which lowercases the
username) and then register_service, as the route does.
"""
import itertools
import random
import string

from app.blueprints.auth.schema import RegisterSchema
from app.blueprints.auth.service import register_service
from app.exceptions import UsernameAlreadyTakenError
from app.models import UserEntity

SEED = 20240616
ITERATIONS = 100
ALPHABET = string.ascii_letters + string.digits + '_'


def _register(username: str, index: int) -> bool:
    """Return True when the registration succeeded, False on a duplicate username."""
    data = RegisterSchema().load({
        'name': 'Prop',
        'username': username,
        'email': f'prop{index}@example.com',
        'password': 'password123',
    })
    try:
        register_service(data)
    except UsernameAlreadyTakenError:
        return False
    return True


def _case_variant(rng: random.Random, username: str) -> str:
    return ''.join(rng.choice((c.lower(), c.upper())) for c in username)


def _assert_stored_lowercase(db_session, context: str) -> None:
    stored = [u.username for u in db_session.query(UserEntity).all()]
    assert all(name == name.lower() for name in stored), f'{context}: stored={stored}'


def test_username_case_variants_register_at_most_once_seeded(db_session):
    rng = random.Random(SEED)
    for i in range(ITERATIONS):
        base = ''.join(rng.choice(ALPHABET) for _ in range(rng.randint(3, 12)))
        variants = [_case_variant(rng, base) for _ in range(rng.randint(2, 5))]
        context = f'seed={SEED} iteration={i} base={base!r} variants={variants}'
        outcomes = [_register(v, i * 10 + k) for k, v in enumerate(variants)]
        assert outcomes.count(True) == 1, f'{context} outcomes={outcomes}'
        assert outcomes[0] is True, context
        matching = db_session.query(UserEntity).filter(
            UserEntity.username == base.lower()).count()
        assert matching == 1, context
        _assert_stored_lowercase(db_session, context)


def test_username_every_case_variant_of_one_name_is_one_user(db_session):
    base = 'aB1'
    variants = [''.join(p) for p in itertools.product(*((c.lower(), c.upper()) for c in base))]
    outcomes = [_register(v, k) for k, v in enumerate(variants)]
    assert outcomes == [True] + [False] * (len(variants) - 1), f'variants={variants}'
    assert db_session.query(UserEntity).count() == 1
    _assert_stored_lowercase(db_session, f'variants={variants}')
