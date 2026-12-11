"""scripts/mypy_all.py: mypy her workspace üyesi için ayrı, kökteki geri kalan kod için bir kez.

Burada betiğin hangi mypy çalıştırmalarını kurduğuna bakıyorum. Gerçek mypy'yi çalıştırmıyorum,
çünkü o birkaç saniye sürer. Betiğin gerçek repoda geçtiğini pre-commit ve CI zaten görüyor.
"""

import importlib.util
from pathlib import Path
from types import ModuleType

SCRIPT = Path(__file__).parents[2] / "scripts" / "mypy_all.py"


def _load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("mypy_all", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


mypy_all = _load_script()


def _workspace(root: Path, members: str) -> Path:
    (root / "pyproject.toml").write_text(
        f"[tool.uv.workspace]\nmembers = {members}\n", encoding="utf-8"
    )
    return root


def test_her_uye_ayri_kokteki_geri_kalan_bir_kez_kontrol_edilir(tmp_path: Path) -> None:
    root = _workspace(tmp_path, '["libs/platform", "services/chat", "services/account"]')

    runs = mypy_all.mypy_runs(root)

    assert runs == [
        ["libs/platform"],
        ["services/chat"],
        ["services/account"],
        [".", "--exclude", "^(libs/platform|services/chat|services/account)/"],
    ]


def test_yildizli_uye_klasorlere_acilir(tmp_path: Path) -> None:
    # uv workspace üyeleri glob olabilir: "services/*".
    for name in ["model", "chat"]:
        (tmp_path / "services" / name).mkdir(parents=True)
    (tmp_path / "services" / "README.md").write_text("klasör değil", encoding="utf-8")
    root = _workspace(tmp_path, '["services/*"]')

    runs = mypy_all.mypy_runs(root)

    assert runs == [
        ["services/chat"],
        ["services/model"],
        [".", "--exclude", "^(services/chat|services/model)/"],
    ]


def test_bir_calistirma_basarisizsa_hepsi_yine_calisir_ve_sonuc_basarisiz_olur(
    tmp_path: Path,
) -> None:
    root = _workspace(tmp_path, '["a", "b"]')
    seen: list[list[str]] = []

    def run(args: list[str]) -> int:
        seen.append(args)
        return 1 if args == ["a"] else 0

    assert mypy_all.main(root, run=run) == 1
    assert seen == [["a"], ["b"], [".", "--exclude", "^(a|b)/"]]


def test_hepsi_gecerse_sonuc_basarili(tmp_path: Path) -> None:
    root = _workspace(tmp_path, '["a"]')

    assert mypy_all.main(root, run=lambda args: 0) == 0
