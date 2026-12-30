"""Скаффолдер должен генерировать импортируемое приложение."""
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]


def run_scaffold(tmp_path, name, human="Задачи"):
    project = tmp_path / "proj"
    project.mkdir()
    for d in ("shared",):
        (project / d).symlink_to(ROOT / d)
    subprocess.run([sys.executable, str(ROOT / "create_app.py"), name, human], cwd=project, check=True,
                   capture_output=True)
    return project


def test_generated_app_imports(tmp_path):
    project = run_scaffold(tmp_path, "tasks")
    assert (project / "apps" / "tasks" / "app.py").exists()
    assert (project / "values" / "tasks.yaml").exists()
    r = subprocess.run([sys.executable, "-c", "import apps.tasks.app; apps.tasks.app.init_db()"],
                       cwd=project, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_hyphen_name_becomes_importable(tmp_path):
    project = run_scaffold(tmp_path, "my-tasks", "Мои задачи")
    r = subprocess.run([sys.executable, "-c", "import apps.my_tasks.main as m; assert m.PORT == 8004  # в пустом проекте первый свободный порт = FIRST_PORT + 1"],
                       cwd=project, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_refuses_existing_without_force(tmp_path):
    project = run_scaffold(tmp_path, "tasks")
    r = subprocess.run([sys.executable, str(ROOT / "create_app.py"), "tasks", "Задачи"], cwd=project, capture_output=True)
    assert r.returncode == 1
