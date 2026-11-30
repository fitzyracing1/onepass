from onepass.estimate import estimate_tokens


def test_empty_is_zero():
    assert estimate_tokens("") == 0


def test_nonempty_is_at_least_one():
    assert estimate_tokens("a") == 1


def test_four_chars_is_one_token():
    assert estimate_tokens("abcd") == 1
    assert estimate_tokens("abcde") == 2
