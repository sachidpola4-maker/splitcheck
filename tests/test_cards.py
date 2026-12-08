from app import cards


def test_luhn_accepts_valid_numbers():
    for number in ("4242424242424242", "5555555555554444", "378282246310005", "4000000000000002"):
        assert cards.luhn_valid(number), number


def test_luhn_rejects_typos_and_junk():
    for number in ("4242424242424241", "1234", "", "4242abcd42424242", "4242 4242 4242 4242"):
        assert not cards.luhn_valid(number), number


def test_clean_then_validate():
    assert cards.luhn_valid(cards.clean("4242 4242-4242 4242"))


def test_only_test_numbers_are_declined():
    assert cards.authorize("4242424242424242") is None
    assert cards.authorize("4000000000000002") == "card_declined"
    assert cards.authorize("4000000000009995") == "insufficient_funds"
