# WordPress import for an independent self-hosted instance

Set DOMAIN and SELFHOST_BLOG_USERNAME for each instance. DOMAIN also controls
allowed hosts, CSRF origins, blog routing and legacy redirect normalization.
The default remains blogtest.kieranl.me for existing installations.

Keep exports and migration bundles outside this public repository. Preserve
byte-for-byte copies of both the WordPress WXR XML and original media TAR.
Prepare an offline bundle using the application environment:

    python -m selfhost.wordpress_import prepare --xml /private/export.xml --media /private/media.tar --output /private/new-bundle --domain blog.example.org

Review bundle.json, its SHA256, the generated wordpress-redirects.json, counts,
original dates and content before importing or publishing. Identical repeated
term definitions are deduplicated; conflicting same-name terms fail for review.
Post dates use the original local WordPress calendar date. Original GMT creation,
modification and comment timestamps are converted for the application's timezone.
HTML is retained and rendered through Mataroa's existing sanitizer. Known internal
quoted URL attributes are rewritten. This does not reproduce WordPress themes,
widgets, pinned posts or category hierarchy. Nested comments become flat comments
with a link to the original parent comment. Original exports retain all metadata.

Create the owner first with notifications_on=False and mail_export_on=False.
The importer preserves that account's password and API key. Apply only to an
otherwise empty, independent instance with email delivery disabled:

    DJANGO_SETTINGS_MODULE=selfhost.settings python -m selfhost.wordpress_import import /private/new-bundle/bundle.json --owner paige
    DJANGO_SETTINGS_MODULE=selfhost.settings python -m selfhost.wordpress_import import /private/new-bundle/bundle.json --owner paige --apply --sha256 REVIEWED_SHA256

Imports are atomic, refuse existing content and require an exact reviewed hash.
Media bytes are verified before import. Imported posts are marked already
broadcast so enabling email later cannot send the historical archive.

Set SELFHOST_REDIRECTS_FILE to a readable generated redirect JSON path. It accepts
only local one-hop paths, and redirects GET/HEAD requests with queries preserved.
Restart the application after changing the file. The old WordPress domain itself
remains controlled by WordPress; this does not redirect visitors from that domain.

Include the database, instance configuration, source revision, redirect map,
private migration bundle and media in protected backups. Keep updates manual.
Do not run processnotifications --no-dryrun until SMTP delivery, sender identity
and the exact test message/destination have been approved separately.
