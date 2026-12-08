"""The math for splitting a bill.

All money is whole cents (integers). Floats can't represent amounts like
$0.10 exactly, and in a payments app a missing or extra cent is a bug.

The one rule everything here must keep: the shares always add up to exactly
the bill total. Dividing $10.00 three ways gives 333.33... cents each, so
somebody has to take the leftover cent. These functions decide who, the same
way every time.
"""


def split_evenly(amount: int, keys) -> dict:
    """Split `amount` cents across `keys` as evenly as whole cents allow.

    1000 cents across 3 people -> 334, 333, 333. The leftover cents go to
    the first keys in sorted order, so the result never depends on the order
    people happened to join in.
    """
    keys = sorted(keys)
    if not keys:
        return {}
    base, leftover = divmod(amount, len(keys))
    return {key: base + (1 if position < leftover else 0) for position, key in enumerate(keys)}


def split_proportionally(amount: int, weights: dict) -> dict:
    """Split `amount` cents in proportion to `weights` (largest remainder method).

    Used for tax and tip: someone who ordered 60% of the food pays 60% of the
    tax. Each person first gets their share rounded down. The few cents left
    over go to the people whose exact share was cut off the most.
    """
    total_weight = sum(weights.values())
    if total_weight == 0:
        return split_evenly(amount, weights.keys())

    shares, remainders = {}, {}
    for key, weight in weights.items():
        shares[key], remainders[key] = divmod(amount * weight, total_weight)

    leftover = amount - sum(shares.values())
    # Biggest cut-off fraction first; ties broken by key so it's repeatable.
    by_need = sorted(weights, key=lambda key: (-remainders[key], key))
    for key in by_need[:leftover]:
        shares[key] += 1
    return shares


def compute_shares(items: list[tuple[int, list]], tax: int, tip: int, people: list) -> dict:
    """Work out what each person owes.

    items   list of (price_cents, [people who claimed it]). An item nobody
            claimed is shared by everyone, like an appetizer for the table.
    people  everyone on the bill.

    Returns {person: {"subtotal", "tax", "tip", "total"}} in cents.
    """
    if not people:
        return {}

    subtotals = {person: 0 for person in people}
    for price, claimed_by in items:
        sharers = [p for p in claimed_by if p in subtotals] or people
        for person, part in split_evenly(price, sharers).items():
            subtotals[person] += part

    tax_parts = split_proportionally(tax, subtotals)
    tip_parts = split_proportionally(tip, subtotals)
    return {
        person: {
            "subtotal": subtotals[person],
            "tax": tax_parts[person],
            "tip": tip_parts[person],
            "total": subtotals[person] + tax_parts[person] + tip_parts[person],
        }
        for person in people
    }
