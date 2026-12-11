"""mypy'yi her workspace üyesi için ayrı, kökteki geri kalan kod için bir kez çalıştırır.

Neden tek çalıştırma değil: her servisin aynı adlı dosyaları var (tests/test_health.py,
migrations/env.py, conftest.py). mypy bunlara aynı modül adını verir ve tek çalıştırmada
"Duplicate module" hatasıyla durur. env.py ve conftest.py adlarını Alembic ve pytest şart
koştuğu için dosyaları yeniden adlandırmak çözüm olmaz.

Üyeler kökteki pyproject.toml'un [tool.uv.workspace] members listesinden okunur. Yeni bir
servis workspace'e eklenince kendiliğinden kontrol edilir. Çalıştırmalar sırayla yapılır ve
aynı .mypy_cache'i kullanır, bu yüzden libs/platform her seferinde baştan incelenmez.

Kullanım (repo kökünden):
    uv run python scripts/mypy_all.py
"""

import re
import subprocess
import sys
import tomllib
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).parents[1]


def mypy_runs(root: Path) -> list[list[str]]:
    """Her mypy çalıştırmasının argümanları. Son çalıştırma üyelerin dışında kalan koddur."""
    with (root / "pyproject.toml").open("rb") as file:
        patterns = tomllib.load(file)["tool"]["uv"]["workspace"]["members"]
    members: list[str] = []
    for pattern in patterns:
        if any(char in pattern for char in "*?["):
            found = sorted(p for p in root.glob(pattern) if p.is_dir())
            members.extend(p.relative_to(root).as_posix() for p in found)
        else:
            members.append(pattern)
    # mypy --exclude yolu her işletim sisteminde / ile karşılaştırır.
    rest = "^(" + "|".join(re.escape(member) for member in members) + ")/"
    return [[member] for member in members] + [[".", "--exclude", rest]]


def _run_mypy(args: list[str]) -> int:
    sys.stdout.write(f"mypy {' '.join(args)}\n")
    sys.stdout.flush()
    # Argümanlar repodaki pyproject.toml'dan gelir, dışarıdan girdi yok.
    command = [sys.executable, "-m", "mypy", *args]
    return subprocess.run(command, cwd=ROOT, check=False).returncode  # noqa: S603


def main(root: Path = ROOT, run: Callable[[list[str]], int] = _run_mypy) -> int:
    """Bütün çalıştırmaları yapar. Biri başarısız olsa da diğerleri çalışır, hatalar görünsün."""
    codes = [run(args) for args in mypy_runs(root)]
    return 1 if any(codes) else 0


if __name__ == "__main__":
    sys.exit(main())
