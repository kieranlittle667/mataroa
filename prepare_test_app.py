"""Build an isolated patched app from this checkout, without instance data."""

import shutil


def prepare(root):
    app = root / "work" / "app"
    if app.exists():
        shutil.rmtree(app)
    app.mkdir(parents=True)
    for name in [
        "main",
        "mataroa",
        "export_base_epub",
        "export_base_hugo",
        "export_base_zola",
        "static",
    ]:
        shutil.copytree(
            root / name,
            app / name,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
    for name in ["manage.py", "pyproject.toml", "uv.lock"]:
        shutil.copyfile(root / name, app / name)
    return app
