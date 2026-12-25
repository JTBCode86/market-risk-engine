"""Numeros e nomes em portugues."""

CLASSES = {
    "ACAO": "Ações",
    "FII": "FIIs",
    "OPCAO": "Opções",
    "CRI": "CRI",
    "CRA": "CRA",
    "DEBENTURE": "Debêntures",
    "RENDA_FIXA": "Renda fixa",
}
METHODS = {"historical": "Histórico", "parametric": "Paramétrico", "monte_carlo": "Monte Carlo"}


def number(value: float, decimals: int = 2) -> str:
    return f"{value:,.{decimals}f}".translate(str.maketrans(",.", ".,"))


def brl(value: float) -> str:
    return ("-" if value < 0 else "") + "R$ " + number(abs(value))


def percent(value: float, decimals: int = 1) -> str:
    return number(value * 100, decimals) + "%"
