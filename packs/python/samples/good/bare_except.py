def f():
    try:
        return int("1")
    except ValueError:
        return 0
