from amo_data.permissions import domain_scope_covers


def test_parent_domain_scope_covers_only_dot_delimited_descendants():
    assert domain_scope_covers("life_history", "life_history")
    assert domain_scope_covers("life_history", "life_history.relationships")
    assert domain_scope_covers("life_history", "life_history.wedding")
    assert not domain_scope_covers("life_history", "life_history2")
    assert not domain_scope_covers("life_history.relationships", "life_history")
    assert not domain_scope_covers("finance", "financeevil")
