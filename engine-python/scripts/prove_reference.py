"""Prova o teste de referencia: coloca um erro por vez em uma copia do motor e ve se ele percebe.

Uso: `python scripts/prove_reference.py`. Leva alguns minutos e nao altera o codigo do projeto. Os
erros ficam em tests/mistakes.py.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from mistakes import MISTAKES, Mistake

PACKAGE = ROOT / "src" / "market_risk_engine"


def main() -> None:
    # cada copia calcula em outro processo; metade dos nucleos deixa o computador usavel
    missed = elsewhere = 0
    with ThreadPoolExecutor(max(1, min(4, (os.cpu_count() or 2) // 2))) as pool:
        results = pool.map(_run, (None, *MISTAKES))
        if found := next(results):
            raise SystemExit(f"sem nenhum erro, a referencia ja falha: {found}")
        for mistake, found in zip(MISTAKES, results, strict=True):
            missed += not found
            elsewhere += found.startswith("so o teste comum")
            print(f"{mistake.area}: {mistake.name} -> {found or 'NAO PERCEBIDO'}", flush=True)
    caught = len(MISTAKES) - missed - elsewhere
    print(f"{len(MISTAKES)} erros: {caught} percebidos pela referencia, {elsewhere} so por um "
          f"teste comum e {missed} por nenhum")
    if missed:
        raise SystemExit(1)


def _run(mistake: Mistake | None) -> str:
    """A primeira carteira que percebe o erro e quantos valores mudam nela.

    Se nenhuma percebe, o teste comum indicado no erro; vazio se nem ele.
    """
    with tempfile.TemporaryDirectory() as folder:
        copy = Path(folder) / PACKAGE.name
        shutil.copytree(PACKAGE, copy, ignore=shutil.ignore_patterns("__pycache__"))
        if mistake:
            path = copy / mistake.file
            text = path.read_text(encoding="utf-8")
            path.write_text(text.replace(mistake.right, mistake.wrong), encoding="utf-8")
        # uma thread por processo: os processos ja rodam ao mesmo tempo
        env = os.environ | {"PYTHONPATH": folder, "OPENBLAS_NUM_THREADS": "1"}
        done = _python(env, __file__, "--compare", folder)
        if done.returncode:
            raise SystemExit(f"{mistake}: a comparacao nao rodou\n{done.stderr}")
        found = done.stdout.strip()
        if not found and mistake and mistake.unit_test:
            path = ROOT / "tests" / mistake.unit_test
            # 1 = algum teste falhou; os outros codigos sao problemas do proprio pytest
            if _python(env, "-m", "pytest", "-q", "-p", "no:cacheprovider", path).returncode == 1:
                found = f"so o teste comum, {mistake.unit_test}"
    return found


def _python(env: dict[str, str], *arguments: str | Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-B", *arguments],
        cwd=ROOT, env=env, capture_output=True, text=True, timeout=600, check=False,
    )


def _compare(folder: str) -> None:
    import reference

    import market_risk_engine

    if Path(folder).resolve() not in Path(market_risk_engine.__file__).resolve().parents:
        raise SystemExit("o motor carregado nao e a copia")
    for name in reference.PORTFOLIOS:
        try:
            actual = reference.calculate(name, Path(folder) / name)
        except Exception as exc:  # noqa: BLE001 - o erro pode aparecer como qualquer excecao
            print(f"{name}: o calculo parou ({type(exc).__name__})")
            return
        if differences := reference.compare(reference.load(name), actual):
            print(f"{name}: {len(differences)} valores")
            return


if __name__ == "__main__":
    if sys.argv[1:2] == ["--compare"]:
        _compare(sys.argv[2])
    else:
        main()
