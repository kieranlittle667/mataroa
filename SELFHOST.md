# Self-hosted Mataroa with categories

This branch maintains the single-blog deployment at https://blogtest.kieranl.me/.
Base: Mataroa v1.5, commit 5e700732ea948354628d328987a039f9352980f3.
The inherited AGPL-3.0 license and upstream history are retained.

## Custom behavior

- Single-blog routing for the configured author, paige, on blogtest.kieranl.me.
- Author-only drafts and future posts; public registration and billing disabled.
- Secure host-only cookies, HTTPS and cache prevention.
- Email delivery disabled through Django's dummy backend. No mail jobs are added.
- Categories with names, descriptions, stable slugs and multiple assignments per post.
- Dashboard category management and category checkboxes in post forms.
- Public category lists and archives show published posts only.
- Owner-scoped category API, with existing upstream API schemas unchanged.
- Additive categories.0001_initial migration; full DB backups preserve assignments.

The deployed selfhost and categories Python/templates are copied unchanged into
this fork. The Dockerfile reads upstream source from the repository root and
applies the existing assertion-checked build_patch.py and category_patch.py.
No production content, private configuration, keys or database backups belong here.
.env.example contains placeholders only. The hostname and author in the adapter
are intentional deployment-specific configuration; changing domains also requires
updating the host checks, routing, Compose health check, DNS, NPM and account domain.

## Branches and remotes

- upstream: https://github.com/mataroablog/mataroa.git, fetch only.
- origin: https://github.com/kieranlittle667/mataroa.git, the only push destination.
- selfhost: custom maintained branch and intended fork default branch.
- main: inherited upstream branch; do not deploy it over this customization.

For each new clone, disable upstream pushes and choose the fork as the push target:

```sh
git remote add upstream https://github.com/mataroablog/mataroa.git
git remote set-url --push upstream https://upstream-push-disabled.invalid/mataroa.git
git config remote.pushDefault origin
git config push.default simple
```

Never open a pull request, issue or comment in upstream for these changes.
A local pre-push hook additionally restricts this working copy to the exact fork URL.
Hooks are local Git configuration and do not follow a fresh clone automatically.

## How to hear about upstream updates

Open https://github.com/mataroablog/mataroa, then Watch, Custom, select Releases,
and Apply. GitHub notifications or email follow your GitHub notification settings.
Forking alone does not subscribe you to releases. Release notifications do not
report every unreleased commit on main. The latest release checked on 6 December
2026 is v1.5, which is the deployed base.

For an on-demand read-only report from this checkout:

```sh
python check_upstream.py
```

This queries the public GitHub releases API and compares the latest stable release
tag with RELEASE.json. API/network failures fail visibly. It does not fetch or
merge Git changes, publish messages, deploy code, or change the running blog.
No background monitoring or automatic deployment is configured by this repository.

## Updating safely

1. Read the new upstream release notes and back up the live database/configuration.
2. Fetch upstream tags: git fetch upstream --tags.
3. Start a local update branch from selfhost, then merge the reviewed release tag.
4. Resolve changes while retaining selfhost, categories and both build patches.
   Patch anchor assertions deliberately fail if an upstream change needs review.
5. Run the category and single-blog regression checks, build the Docker image,
   and rehearse migrations on an isolated PostgreSQL 17 restore of the live DB.
6. Check draft privacy, category ownership, API behavior, published archives,
   images, login and disabled email. Update RELEASE.json only after validation.
7. Review and approve the final fork changes before pushing. Review and approve
   the deployment before changing Servarica. Keep the prior image and backup.

Do not replace selfhost with the upstream main branch or use Sync fork to discard
custom commits. Do not run git reset --hard upstream/main on the custom branch.
Future upstream versions may need compatibility fixes; passing today's tests
cannot guarantee compatibility with a future release.

## Tests and build

Use Python 3.13 and uv 0.9.11 with the committed upstream lockfile:

```sh
uv sync --frozen --all-groups
uv run --no-sync python run_tests.py
uv run --no-sync python run_regression.py
docker build -t local/mataroa:v1.5-selfhost2-categories .
```

run_tests.py uses isolated SQLite by default. To exercise PostgreSQL, set
SELFHOST_TEST_DATABASE_URL to a disposable PostgreSQL URL; Django creates and
destroys its test database and needs the corresponding database permissions.
Never point tests at the production database. run_regression.py always uses an
isolated SQLite file under work/. Both scripts build a patched app under work/.
The fork workflow runs the 39 category tests on PostgreSQL 17, the existing
single-blog regression assertions, and a Docker build. It has read-only repository
permissions and does not publish images or deploy. Inherited deploy/image jobs
are restricted to the upstream repository identity, so they do not run in this fork.

## Deployment layout and backups

The live installation is /opt/mataroa, managed through Servarica's NPM.
The live compose.yml remains the approved deployment configuration. This repository
keeps its equivalent as compose.selfhost.yml to distinguish it from upstream's
local-development docker-compose.yml. It expects the external proxy network and
local .env. Do not run it casually: its project name is mataroa and its persistent
volume names refer to the real application when used on Servarica.

For a future reviewed deployment, build from this root. Transfer only the reviewed
application/configuration changes, retaining the server's .env and persistent DB.
When staging the backup script's expected layout, install compose.selfhost.yml as
/opt/mataroa/compose.yml. backup.py remains a server-side script for that layout;
it is not a script to run against this source checkout.

The verified live backup command is sudo python3 /opt/mataroa/backup.py.
It saves a PostgreSQL custom dump plus protected configuration/source archive,
including categories and category_patch.py, and retains seven backup pairs.
The existing restic ExecStartPre hook runs it before the host backup.
Upstream content exports do not include the added category metadata; use full DB
backups or the category API to preserve category assignments.

Creating/pushing this fork does not change the running site, DNS or NPM.
