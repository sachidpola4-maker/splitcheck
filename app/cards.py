"""Card checks and a pretend card network.

No real money moves anywhere in this project. Any valid card number is
approved except a few test numbers that are wired to fail, so the decline
path can be tried.
"""

DECLINES = {
    "4000000000000002": "card_declined",
    "4000000000009995": "insufficient_funds",
}


def clean(number: str) -> str:
    return number.replace(" ", "").replace("-", "")


def luhn_valid(number: str) -> bool:
    """The checksum every real card number passes. Catches typos.

    From the right, double every second digit, subtract 9 from anything over
    9, and the sum must be divisible by 10.
    """
    if not number.isdigit() or not 12 <= len(number) <= 19:
        return False
    total = 0
    for position, char in enumerate(reversed(number)):
        digit = int(char)
        if position % 2 == 1:
            digit *= 2
            if digit > 9:
                digit -= 9
        total += digit
    return total % 10 == 0


def authorize(number: str) -> str | None:
    """Ask the pretend network. Returns None if approved, else a decline code."""
    return DECLINES.get(number)
