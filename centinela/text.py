"""Textos en español: coma decimal y fechas día/mes/año. Los datos siguen en ISO y en punto."""


def num(value: float, digits: int = 2) -> str:
    return f"{value:.{digits}f}".replace(".", ",")


def price(value: float) -> str:
    return num(value, 2 if abs(value) >= 1 else 4)


def day(iso: str) -> str:
    year, month, date = iso[:10].split("-")
    return f"{date}/{month}/{year}"
