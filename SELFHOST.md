# Self-hosted Mataroa with categories and tags

This branch maintains the single-blog deployment at https://blogtest.kieranl.me/.
Base: Mataroa v1.5, commit 5e700732ea948354628d328987a039f9352980f3.
The inherited AGPL-3.0 license and upstream history are retained.

## Custom behavior

- Single-blog routing for the configured author, paige, on blogtest.kieranl.me.
- Author-only drafts and future posts; public registration and billing disabled.
- Secure host-only cookies, HTTPS and cache prevention.
- Optional confirmed email subscriptions through SMTP2GO; other application email stays disabled. Newsletter delivery is controlled per deployment.
- Categories with names, descriptions, stable slugs and multiple assignments per post.
- Dashboard category management and category checkboxes in post forms.
- Public category lists and archives show published posts only.
- Public `/search/` searches published post titles and text, with linked headings and 20 results per page.
- The home page shows 20 published posts per page, with Previous page and Next page links.
- Dashboard > Manage posts lists posts by status and supports bulk Hide, Archive, Restore and Delete.
- Hide and Archive make posts private across direct links, search, categories, tags, RSS and the sitemap, while preserving their dates and content.
- Bulk actions require a selection review and confirmation. Restore keeps original publication dates and suppresses subscriber emails; Delete permanently removes selected posts and their comments.
- The additive selfhost.0002_postvisibility migration stores visibility separately from the original post data.
- Django stays on the supported 6.0 patch series, starting with security release 6.0.11.
- Five failed sign-ins from one connection trigger a cooldown of up to ten minutes. Reading and existing signed-in editing sessions remain available. Login protection stores keyed address hashes, not raw addresses, usernames or passwords, and prunes expired records through the existing housekeeping job.
- New login sessions last two weeks. Essential cookies remain Secure and SameSite=Lax, with HttpOnly session cookies.
- HSTS applies to the blog hostname for one week, without includeSubDomains or preload. Private rate-limit cache files live outside the media directory.
- NPM must remain the only HTTP entry point to the web container and must overwrite X-Real-IP. The Cloudflare network list in selfhost/cloudflare_ips.py determines when to trust CF-Connecting-IP; review it against Cloudflare's published lists during updates.
- Owner-scoped category API, with existing upstream API schemas unchanged.
- Independent post tags with native editor checkboxes, dashboard management and published-post archives.
- Owner-scoped /api/tags/ and /api/posts/<slug>/tags/ endpoints.
- Additive categories.0001_initial and posttags.0001_initial migrations; full DB backups preserve both assignments.

This fork retains the single-blog adaptation and category feature; the local
post-tags change extends the editor while preserving those existing behaviors. The Dockerfile reads upstream source from the repository root and
applies the assertion-checked build_patch.py, category_patch.py and tags_patch.py.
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
4. Resolve changes while retaining selfhost, categories, posttags and all three build patches.
   Patch anchor assertions deliberately fail if an upstream change needs review.
5. Run the category/tag and single-blog regression checks, build the Docker image,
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
docker build -t local/mataroa:v1.5-selfhost3-categories-tags .
```

run_tests.py uses isolated SQLite by default. To exercise PostgreSQL, set
SELFHOST_TEST_DATABASE_URL to a disposable PostgreSQL URL; Django creates and
destroys its test database and needs the corresponding database permissions.
Never point tests at the production database. run_regression.py always uses an
isolated SQLite file under work/. Both scripts build a patched app under work/.
The fork workflow runs the category, tag and coexistence tests on PostgreSQL 17, the existing
single-blog regression assertions, and a Docker build. It has read-only repository
permissions and does not publish images or deploy. Inherited deploy/image jobs
are restricted to the upstream repository identity, so they do not run in this fork.

## Deployment layout and backups

The live installation is /opt/mataroa, managed through Servarica's NPM.
The live compose.yml builds web directly from this fork using a pinned full commit
hash. The server is currently pinned to 0676f3f4c8bc91ec8658c906300c3db19529ca1b;
this local post-tags change has not been approved, pushed or deployed yet.
The selfhost branch is the maintenance line; pushes do not automatically deploy.

compose.selfhost.yml in this checkout is a reference for building from a local
source tree. Do not overwrite the live server Compose file with it as-is: that
would discard the server's remote Git context pin. The reference expects the
external proxy network, local .env and mataroa project/volume names; do not run it
casually on Servarica or recreate the production database volume.

For a future approved deployment, update only the existing server web build
context to https://github.com/kieranlittle667/mataroa.git#FULL_APPROVED_COMMIT,
its OCI revision/version labels and matching image tag. Keep .env, media, networks,
volumes and database service unchanged. Retain a source archive of that exact
commit plus backup/configuration and prior image before switching web. Rehearse
migrations against an isolated PostgreSQL restore, apply only reviewed migrations,
and check content, dates, categories/tags, privacy, images and disabled email.
No upstream pushes, automatic pull, background rebuild or deployment is configured.
backup.py is installed for /opt/mataroa and its live compose.yml, not run against
this source checkout. See the server's FORK.md for manual build/update commands.

The verified live backup command is sudo python3 /opt/mataroa/backup.py.
It saves a PostgreSQL custom dump plus protected configuration/source archive,
including categories and category_patch.py, and retains seven backup pairs.
The existing restic ExecStartPre hook runs it before the host backup.
Upstream content exports do not include the added category metadata; use full DB
backups or the category API to preserve category assignments.

Creating/pushing this fork does not change the running site, DNS or NPM.


## Post tags

Manage tags at /dashboard/tags/. A post may have multiple tags and categories or
neither. Create tags from the dashboard, then use the native checkbox selections
in the post editor. Rename keeps the tag URL stable; deleting a tag keeps posts,
comments, images and category assignments. No automatic tags. A small dependency-free script filters the native checkboxes.
The public /tags/ index and /tags/<slug>/ archive only expose published posts;
draft-only, future-only and empty tags are hidden even when their URL is guessed.
Tag API uses bearer authentication, owner-scoped identifiers and JSON errors.
PUT /api/posts/<slug>/tags/ accepts {"tag_ids": [1, 2]}; [] clears tags only.
Legacy post API edits preserve both tag and category assignments.
Standard upstream content exports omit the custom category/tag metadata. Full
PostgreSQL backups retain both. WordPress import/export conversion is a separate
reviewed change; it is not included in this feature.
The server remains pinned to its previously approved commit until a new commit
and deployment are explicitly approved. Tags add no jobs, email or auto deployment.


### Searchable tag selection

Search tags filters the native checkboxes by name without a network request.
Selected tags remain visible and checked even when they do not match the search.
Clearing search or pressing Escape restores the full list. Enter in the search
field does not submit the post. A polite status announces matches and selected
counts. A focused checkbox stays visible while it is being deselected.
The search field is not submitted; normal checked tag IDs remain the source of
truth. Without JavaScript the search controls stay hidden and all native choices
are usable. No dependencies, tag creation, content changes or database changes
are introduced by filtering. Names are matched case-insensitively as text, without
inserting tag names as HTML.

## Confirmed email subscriptions

See [SELFHOST-NEWSLETTER.md](SELFHOST-NEWSLETTER.md) for the opt-in mail backend,
confirmation flow, scheduled delivery, retention and privacy requests. Email
remains disabled until each instance is explicitly configured and approved.
