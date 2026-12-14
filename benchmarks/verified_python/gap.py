def gap(x: int, y: int) -> int:
    """ensures out == (y - x if x < y else x - y)"""
    return x - y if x >= y else y - x
