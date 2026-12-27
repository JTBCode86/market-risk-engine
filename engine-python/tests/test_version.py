import re
from pathlib import Path

from market_risk_engine import __version__

ROOT = Path(__file__).parents[2]


def _found(file: str, pattern: str) -> list[str]:
    return re.findall(pattern, (ROOT / file).read_text(encoding="utf-8"))


def test_every_file_has_the_same_version():
    # os selos ficam no repositorio: os de fora somem quando o servico deles demora
    assert _found("docs/img/selos/versao.svg", r">([\d.]+)</text>") == [__version__]
    assert _found("README.md", r'MRE_VERSION = "([\d.]+)"') == [__version__]
    assert __version__ in _found("api-java/pom.xml", r"\n  <version>([\d.]+)</version>")
    assert _found("CHANGELOG.md", r"\n## \[([\d.]+)\]")[0] == __version__
