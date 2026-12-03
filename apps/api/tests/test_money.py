from app.money import looks_like_card_number, platform_fee


def test_fee_is_2_9_percent_plus_30_cents():
    assert platform_fee(31000) == 929      # 899 + 30
    assert platform_fee(10000) == 320
    assert platform_fee(50) == 31          # 1.45 rounds to 1, plus 30


def test_fee_rounds_half_up():
    assert platform_fee(500) == 45         # 14.5 rounds to 15, plus 30


def test_card_numbers_are_detected():
    assert looks_like_card_number("4242 4242 4242 4242")
    assert looks_like_card_number("4242-4242-4242-4242")
    assert not looks_like_card_number("4242 4242 4242 4241")      # fails Luhn
    assert not looks_like_card_number("Spin class, 4 guests")
    assert not looks_like_card_number("order 1234567890123456 for Ana")
