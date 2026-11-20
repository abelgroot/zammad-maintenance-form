from app import access_control as ac


def test_default_role_is_edit():
    assert ac.get_role("someone@example.org") == "edit"


def test_set_and_remove_role():
    ac.set_role("a@example.org", "full")
    assert ac.get_role("a@example.org") == "full"
    ac.remove_grant("a@example.org")
    assert ac.get_role("a@example.org") == "edit"
