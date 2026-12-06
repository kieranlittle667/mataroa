import os, sys, pathlib, shutil, subprocess

root = pathlib.Path(__file__).resolve().parent
app = root / "work/app"
from prepare_test_app import prepare

app = prepare(root)
for name in ["selfhost", "categories", "posttags"]:
    shutil.copytree(root / name, app / name, dirs_exist_ok=True)
for name in ["build_patch.py", "category_patch.py", "tags_patch.py"]:
    subprocess.run([sys.executable, str(root / name)], cwd=app, check=True)
sys.path.insert(0, str(app))
os.chdir(app)
os.environ.update(
    DJANGO_SETTINGS_MODULE="selfhost.settings",
    SECRET_KEY="local-category-tests-only",
    DOMAIN="blogtest.kieranl.me",
    DATABASE_URL=os.getenv(
        "SELFHOST_TEST_DATABASE_URL", "postgres://unused:unused@localhost/unused"
    ),
)
from django.conf import settings

if not os.getenv("SELFHOST_TEST_DATABASE_URL"):
    settings.DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": str(root / "work/development.sqlite3"),
        }
    }
import django

django.setup()
from django.core.management import call_command

call_command("check")
call_command("makemigrations", "--check", "--dry-run", verbosity=1)
call_command(
    "test",
    *(sys.argv[1:] or ["categories", "posttags", "selfhost"]),
    verbosity=2,
    interactive=False,
)
