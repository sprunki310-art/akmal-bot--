"""Разбор чисел из пользовательского ввода."""
import math


def finite_float(value) -> float:
    """float(value), но без NaN и ±inf. Бросает ValueError/TypeError, как и обычный float().

    Flask принимает в JSON литералы NaN и Infinity, а `nan` в сравнениях всегда False — такие суммы
    проходили проверки вида `amount < min` и портили баланс (в SQLite NaN превращается в NULL)."""
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("not a finite number")
    return number
