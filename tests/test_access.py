from app import access_control as ac


def test_default_role_is_edit():
    assert ac.get_role("someone@example.org") == "edit"


def test_set_and_remove_role():
    ac.set_role("a@example.org", "full")
    assert ac.get_role("a@example.org") == "full"
    ac.remove_grant("a@example.org")
    assert ac.get_role("a@example.org") == "edit"


def test_ministry_permission_is_env_only(monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "ministry_submit_logins", "Boss@Example.org, wang@example.org")
    assert ac.can_mark_ministry("boss@example.org")
    assert ac.can_mark_ministry("WANG@example.org")
    ac.set_role("other@example.org", "full")  # full access does not imply it
    assert not ac.can_mark_ministry("other@example.org")
