"""Recalcula o teste de referencia, mostra o que mudou e guarda o resultado novo.

Uso: `python scripts/update_reference.py`. Rode so quando a mudanca nos numeros for esperada, e
explique o motivo no PR. Os arquivos ficam em tests/expected.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
import reference


def main() -> None:
    for name in reference.PORTFOLIOS:
        with tempfile.TemporaryDirectory() as folder:
            actual = reference.calculate(name, Path(folder))
        if not reference.exists(name):
            print(f"{name}: guardado pela primeira vez")
        else:
            expected = reference.load(name)
            print(reference.describe(name, expected, actual))
            # sem mudanca de verdade, o arquivo nao muda so pelo arredondamento
            if not reference.compare(expected, actual):
                continue
        reference.save(name, actual)


if __name__ == "__main__":
    main()
