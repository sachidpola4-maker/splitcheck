import random

from app.split import compute_shares, split_evenly, split_proportionally


def test_split_evenly_gives_leftover_cents_to_first_keys():
    assert split_evenly(1000, ["a", "b", "c"]) == {"a": 334, "b": 333, "c": 333}
    assert split_evenly(1001, ["a", "b", "c"]) == {"a": 334, "b": 334, "c": 333}
    assert split_evenly(900, ["a", "b", "c"]) == {"a": 300, "b": 300, "c": 300}


def test_split_evenly_ignores_input_order():
    assert split_evenly(100, ["c", "a", "b"]) == split_evenly(100, ["a", "b", "c"])


def test_split_evenly_edge_cases():
    assert split_evenly(500, []) == {}
    assert split_evenly(0, ["a", "b"]) == {"a": 0, "b": 0}
    assert split_evenly(1, ["a", "b"]) == {"a": 1, "b": 0}
    assert split_evenly(799, ["a"]) == {"a": 799}


def test_proportional_split_follows_weights():
    # 60% / 40% of the food -> 60% / 40% of a $10.00 tip.
    assert split_proportionally(1000, {"a": 60, "b": 40}) == {"a": 600, "b": 400}


def test_proportional_split_hands_leftover_to_largest_remainder():
    # Exact shares are 33.33, 33.33, 33.33 -> one spare cent, ties go to "a".
    assert split_proportionally(100, {"a": 1, "b": 1, "c": 1}) == {"a": 34, "b": 33, "c": 33}
    # Exact shares 14.29, 28.57, 57.14 -> floors 14, 28, 57 = 99; "b" lost the most.
    assert split_proportionally(100, {"a": 1, "b": 2, "c": 4}) == {"a": 14, "b": 29, "c": 57}


def test_proportional_split_with_no_weights_falls_back_to_even():
    assert split_proportionally(100, {"a": 0, "b": 0}) == {"a": 50, "b": 50}


def test_someone_with_nothing_pays_no_tax():
    assert split_proportionally(99, {"a": 0, "b": 500}) == {"a": 0, "b": 99}


def test_simple_dinner():
    # Ana: $12.00 burger. Ben: $8.00 salad. They share $6.00 fries.
    items = [(1200, ["ana"]), (800, ["ben"]), (600, ["ana", "ben"])]
    shares = compute_shares(items, tax=208, tip=520, people=["ana", "ben"])
    assert shares["ana"] == {"subtotal": 1500, "tax": 120, "tip": 300, "total": 1920}
    assert shares["ben"] == {"subtotal": 1100, "tax": 88, "tip": 220, "total": 1408}
    assert shares["ana"]["total"] + shares["ben"]["total"] == 2600 + 208 + 520


def test_unclaimed_items_are_shared_by_everyone():
    shares = compute_shares([(900, [])], tax=0, tip=0, people=["a", "b", "c"])
    assert [shares[p]["total"] for p in "abc"] == [300, 300, 300]


def test_claims_from_people_not_on_the_bill_are_ignored():
    shares = compute_shares([(1000, ["ghost"])], tax=0, tip=0, people=["a", "b"])
    assert shares["a"]["total"] + shares["b"]["total"] == 1000


def test_person_who_claimed_nothing_owes_nothing():
    shares = compute_shares([(1000, ["a"])], tax=80, tip=200, people=["a", "b"])
    assert shares["b"]["total"] == 0
    assert shares["a"]["total"] == 1280


def test_no_people_means_no_shares():
    assert compute_shares([(1000, [])], tax=80, tip=0, people=[]) == {}


def test_shares_always_add_up_to_the_bill_total():
    """The rule that matters most. 500 random bills, checked to the cent."""
    rng = random.Random(42)
    for _ in range(500):
        people = list(range(rng.randint(1, 8)))
        items = []
        for _ in range(rng.randint(1, 12)):
            price = rng.randint(1, 9_999)
            claimed_by = rng.sample(people, rng.randint(0, len(people)))
            items.append((price, claimed_by))
        tax, tip = rng.randint(0, 3_000), rng.randint(0, 5_000)

        shares = compute_shares(items, tax, tip, people)

        assert sum(s["total"] for s in shares.values()) == sum(p for p, _ in items) + tax + tip
        assert sum(s["tax"] for s in shares.values()) == tax
        assert sum(s["tip"] for s in shares.values()) == tip
        assert all(s["total"] >= 0 for s in shares.values())
