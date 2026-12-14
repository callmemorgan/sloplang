def advance(i: int, limit: int) -> int:
    """requires i <= limit
    ensures i <= out <= limit and out == (i + 1 if i < limit else limit)
    """
    return i if i == limit else i + 1
