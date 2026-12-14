def transfer(src: int, dst: int, n: int) -> tuple[int, int]:
    """requires n <= src and dst + n <= 4294967295
    ensures out == (src - n, dst + n)
    """
    return src - n, dst + n
