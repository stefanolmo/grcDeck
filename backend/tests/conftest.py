import os

os.environ.setdefault("GRC_TESTING", "1")

import pytest  # noqa: E402
from django.core.cache import cache  # noqa: E402
from rest_framework.test import APIClient  # noqa: E402

from apps.accounts.models import Role, User  # noqa: E402

PASSWORD = "correct-horse-battery-9"


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()


@pytest.fixture(autouse=True)
def _reset_machines():
    from apps.core import statemachine

    statemachine.invalidate()
    yield
    statemachine.invalidate()


@pytest.fixture
def api():
    return APIClient(enforce_csrf_checks=False)


def make_user(email="user@example.com", role=Role.VIEWER, **kw):
    return User.objects.create_user(email=email, password=PASSWORD, role=role, **kw)


@pytest.fixture
def user(db):
    return make_user()


@pytest.fixture
def admin_user(db):
    return make_user("admin@example.com", Role.ADMIN)


@pytest.fixture
def auth_client(api, user):
    api.force_authenticate(user)
    return api
