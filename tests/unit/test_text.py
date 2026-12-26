from centinela.text import day, num, price


def test_spanish_formats() -> None:
    assert num(3.14159) == "3,14"
    assert num(9999.5, 1) == "9999,5"
    assert num(10414.94, 1) == "10.414,9"
    assert price(0.75831) == "0,7583"
    assert day("2026-03-05T10:00:00Z") == "05/03/2026"
