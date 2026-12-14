def mid(lo: int, hi: int) -> int:
    """requires lo <= hi
    ensures out == (lo + hi) // 2
    """
    return lo + (hi - lo) // 2
