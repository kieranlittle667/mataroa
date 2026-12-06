"""Prepare an audited WXR bundle and import it into an otherwise empty instance.

Preparing and dry runs never write to an application database. Applying requires
an explicit --apply and the exact reviewed bundle SHA256. No network calls.
"""

import argparse
import hashlib
import json
import re
import tarfile
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit
from zoneinfo import ZoneInfo

from django.core.validators import validate_domain_name
from django.utils.text import slugify

WP = {"wp": "http://wordpress.org/export/1.2/"}
CONTENT = "{http://purl.org/rss/1.0/modules/content/}encoded"
FORMAT = "mataroa-wordpress-bundle-v1"


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def safe_slug(value, name, used, limit):
    candidate = unquote(value)
    if not re.fullmatch(r"[-a-zA-Z0-9_]+", candidate or "") or len(candidate) > limit:
        candidate = slugify(name)[: limit - 12] or "imported"
    base = candidate
    number = 2
    while candidate in used:
        candidate = f"{base[: limit - 12]}-{number}"
        number += 1
    used.add(candidate)
    return candidate


def prepare_bundle(xml_path, media_path, output, domain):
    import xml.etree.ElementTree as ET

    validate_domain_name(domain)
    raw = Path(xml_path).read_bytes()
    if b"<!DOCTYPE" in raw or b"<!ENTITY" in raw:
        raise ValueError("DTD/entity declarations are not accepted")
    channel = ET.fromstring(raw).find("channel")
    if channel is None:
        raise ValueError("Expected WXR channel")
    source = channel.findtext("wp:base_blog_url", namespaces=WP) or channel.findtext(
        "link"
    )
    source_host = urlsplit(source).hostname
    if not source_host:
        raise ValueError("Missing source blog URL")
    out = Path(output)
    if out.exists():
        raise ValueError("Bundle output directory must be new")
    out.mkdir(parents=True)
    (out / "media").mkdir()
    bundle = {
        "format": FORMAT,
        "source_site": source,
        "target_domain": domain,
        "xml_sha256": sha256(raw),
        "media_archive_sha256": sha256(Path(media_path).read_bytes()),
        "blog_title": channel.findtext("title") or "Blog",
        "blog_byline": channel.findtext("description") or "",
        "categories": [],
        "tags": [],
        "posts": [],
        "pages": [],
        "comments": [],
        "media": [],
        "redirects": {},
        "notes": [],
    }
    term_maps = {}
    for kind, element, name_field, slug_field, desc_field in [
        (
            "categories",
            "category",
            "cat_name",
            "category_nicename",
            "category_description",
        ),
        ("tags", "tag", "tag_name", "tag_slug", "tag_description"),
    ]:
        used = set()
        names = {}
        term_maps[kind] = {}
        for node in channel.findall("wp:" + element, WP):
            name = node.findtext("wp:" + name_field, default="", namespaces=WP).strip()
            description = node.findtext("wp:" + desc_field, default="", namespaces=WP)
            if not name or len(name) > 100 or len(description) > 500:
                raise ValueError("Term name/description requires explicit review")
            old_slug = node.findtext("wp:" + slug_field, default="", namespaces=WP)
            tid = node.findtext("wp:term_id", namespaces=WP)
            if name.lower() in names:
                previous = names[name.lower()]
                if (
                    previous["source_slug"] != old_slug
                    or previous["description"] != description
                ):
                    raise ValueError("Conflicting duplicate term requires review")
                bundle["notes"].append(
                    f"Duplicate {kind} definition {tid} aliases {previous['source_id']}"
                )
                continue
            record = {
                "source_id": tid,
                "name": name,
                "source_slug": old_slug,
                "slug": safe_slug(old_slug, name, used, 120),
                "description": description,
                "source_parent": node.findtext(
                    "wp:category_parent", default="", namespaces=WP
                ),
            }
            names[name.lower()] = record
            bundle[kind].append(record)
            term_maps[kind][old_slug] = tid
    items = channel.findall("item")
    post_slugs, page_slugs = set(), set()
    owners = {
        n.findtext("wp:author_id", namespaces=WP)
        for n in channel.findall("wp:author", WP)
    }

    def add_redirect(url, target):
        parts = urlsplit(url or "")
        if parts.hostname == source_host:
            path = unquote(parts.path)
            if path != target:
                if path in bundle["redirects"] and bundle["redirects"][path] != target:
                    raise ValueError("Conflicting original URLs")
                bundle["redirects"][path] = target

    media_nodes = []
    for node in items:
        kind = node.findtext("wp:post_type", namespaces=WP)
        if kind in {"post", "page", "attachment"}:
            source_id = node.findtext("wp:post_id", default="", namespaces=WP)
            if not re.fullmatch(r"[1-9][0-9]*", source_id):
                raise ValueError("Expected a positive numeric WordPress post ID")
        if kind == "attachment":
            media_nodes.append(node)
            continue
        if kind not in ("post", "page"):
            bundle["notes"].append("Archived-only WordPress type: " + str(kind))
            continue
        if node.findtext("wp:post_password", default="", namespaces=WP):
            raise ValueError(
                "Password-protected content requires a separate privacy mapping"
            )
        status = node.findtext("wp:status", namespaces=WP)
        if kind == "page" and status != "publish":
            raise ValueError("Non-public pages need a separate privacy mapping")
        local = node.findtext("wp:post_date", namespaces=WP) or ""
        date = datetime.strptime(local, "%Y-%m-%d %H:%M:%S").date().isoformat()
        title = node.findtext("title") or "Untitled"
        if len(title) > 300:
            raise ValueError("Title exceeds Mataroa limit")
        old_slug = node.findtext("wp:post_name", default="", namespaces=WP)
        slug = safe_slug(
            old_slug, title, post_slugs if kind == "post" else page_slugs, 300
        )
        target = "/blog/" + slug + "/" if kind == "post" else "/" + slug + "/"
        record = {
            "source_id": node.findtext("wp:post_id", namespaces=WP),
            "title": title,
            "slug": slug,
            "source_slug": old_slug,
            "body": node.findtext(CONTENT) or "",
            "source_url": node.findtext("link"),
            "source_status": status,
            "published_at": date if status in ("publish", "future") else None,
            "created_gmt": node.findtext("wp:post_date_gmt", namespaces=WP),
            "modified_gmt": node.findtext("wp:post_modified_gmt", namespaces=WP),
            "sticky": node.findtext("wp:is_sticky", default="0", namespaces=WP) == "1",
            "comment_status": node.findtext("wp:comment_status", namespaces=WP),
            "category_ids": [],
            "tag_ids": [],
        }
        if kind == "post":
            for term in node.findall("category"):
                kind_name, field = {
                    "category": ("categories", "category_ids"),
                    "post_tag": ("tags", "tag_ids"),
                }.get(term.get("domain"), (None, None))
                if kind_name:
                    term_id = term_maps[kind_name].get(term.get("nicename"))
                    if term_id is None:
                        raise ValueError(
                            "Post term does not match an exported definition"
                        )
                    record[field].append(term_id)
            for comment in node.findall("wp:comment", WP):
                body = comment.findtext("wp:comment_content", default="", namespaces=WP)
                cid = comment.findtext("wp:comment_id", namespaces=WP)
                parent = comment.findtext(
                    "wp:comment_parent", default="0", namespaces=WP
                )
                if parent != "0":
                    body = (
                        f'<p><a href="#comment-{int(parent)}">In reply to an earlier comment</a></p>\n\n'
                        + body
                    )
                bundle["comments"].append(
                    {
                        "source_id": int(cid),
                        "post_source_id": record["source_id"],
                        "parent_source_id": parent,
                        "body": body,
                        "name": comment.findtext(
                            "wp:comment_author", default="Anonymous", namespaces=WP
                        ),
                        "email": comment.findtext(
                            "wp:comment_author_email", default="", namespaces=WP
                        ),
                        "created_gmt": comment.findtext(
                            "wp:comment_date_gmt", namespaces=WP
                        ),
                        "approved": comment.findtext(
                            "wp:comment_approved", namespaces=WP
                        )
                        == "1",
                        "is_author": comment.findtext(
                            "wp:comment_user_id", namespaces=WP
                        )
                        in owners,
                    }
                )
        bundle["posts" if kind == "post" else "pages"].append(record)
        if status == "publish":
            add_redirect(record["source_url"], target)
    with tarfile.open(media_path, "r:*") as archive:
        files = {}
        for item in archive:
            path = PurePosixPath(item.name)
            if (
                path.is_absolute()
                or ".." in path.parts
                or not (item.isfile() or item.isdir())
            ):
                raise ValueError("Unsafe archive path or entry")
            if item.isfile():
                files[item.name] = item
        for node in media_nodes:
            url = node.findtext("wp:attachment_url", namespaces=WP)
            filename = PurePosixPath(unquote(urlsplit(url).path)).name
            candidates = [
                info
                for name, info in files.items()
                if PurePosixPath(name).name == filename
            ]
            if len(candidates) != 1:
                raise ValueError("Missing or ambiguous original media file")
            with archive.extractfile(candidates[0]) as f:
                data = f.read()
            ext = filename.rsplit(".", 1)[-1].lower()
            ext = "jpeg" if ext == "jpg" else ext
            if ext not in ["jpeg", "png", "gif", "webp"]:
                raise ValueError(
                    "Non-image attachment requires a separate storage plan"
                )
            pid = node.findtext("wp:post_id", namespaces=WP)
            relative = f"media/wp-{pid}.{ext}"
            (out / relative).write_bytes(data)
            bundle["media"].append(
                {
                    "source_id": pid,
                    "name": filename.rsplit(".", 1)[0],
                    "slug": "wp-" + pid,
                    "extension": ext,
                    "file": relative,
                    "sha256": sha256(data),
                    "source_url": url,
                }
            )
            add_redirect(url, f"/images/wp-{pid}.{ext}")
    # Preserve original HTML/body text. Rewrite only known internal URL attributes.
    replacements = {
        "https://" + source_host + path: target
        for path, target in bundle["redirects"].items()
    }
    replacements.update(
        {
            "http://" + source_host + path: target
            for path, target in bundle["redirects"].items()
        }
    )
    for record in bundle["posts"] + bundle["pages"] + bundle["comments"]:
        for old, new in sorted(replacements.items(), key=lambda x: -len(x[0])):
            record["body"] = (
                record["body"]
                .replace('"' + old + '"', '"' + new + '"')
                .replace("'" + old + "'", "'" + new + "'")
            )
    (out / "bundle.json").write_text(
        json.dumps(bundle, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    (out / "wordpress-redirects.json").write_text(
        json.dumps(bundle["redirects"], indent=2), encoding="utf-8"
    )
    return bundle


def import_bundle(path, username, apply=False, expected_sha256=None):
    from django.conf import settings
    from django.core.management.color import no_style
    from django.db import connection, transaction
    from django.utils import timezone

    from categories.models import Category
    from main.models import Comment, Image, Page, Post, User
    from posttags.models import Tag

    path = Path(path)
    raw = path.read_bytes()
    digest = sha256(raw)
    if expected_sha256 and digest != expected_sha256:
        raise ValueError("Bundle differs from the reviewed SHA256")
    if apply and not expected_sha256:
        raise ValueError("--apply requires the exact reviewed bundle SHA256")
    bundle = json.loads(raw)
    if (
        bundle.get("format") != FORMAT
        or bundle["target_domain"] != settings.CANONICAL_HOST
    ):
        raise ValueError("Wrong bundle format or target domain")
    if settings.EMAIL_BACKEND != "django.core.mail.backends.dummy.EmailBackend" or getattr(settings, "SELFHOST_MAIL_ENABLED", False):
        raise ValueError("Imports require email delivery to be disabled")
    for record in bundle["media"]:
        file = (path.parent / record["file"]).resolve()
        if (
            not file.is_relative_to(path.parent.resolve())
            or sha256(file.read_bytes()) != record["sha256"]
        ):
            raise ValueError("Media path/hash mismatch")
    summary = {
        key: len(bundle[key])
        for key in ["posts", "pages", "comments", "categories", "tags", "media"]
    }
    summary.update(
        {
            "bundle_sha256": digest,
            "target_domain": bundle["target_domain"],
            "applied": False,
        }
    )

    def check_empty():
        if any(
            model.objects.exists()
            for model in [Post, Page, Comment, Category, Tag, Image]
        ):
            raise ValueError("Import refuses an instance with existing content")

    check_empty()
    if not apply:
        return summary

    def timestamp(value):
        if value and not value.startswith("0000-"):
            instant = datetime.strptime(value, "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC)
            if not settings.USE_TZ:
                return instant.astimezone(ZoneInfo(settings.TIME_ZONE)).replace(
                    tzinfo=None
                )
            return instant
        return None

    with transaction.atomic():
        user = User.objects.select_for_update().get(username=username)
        check_empty()
        if user.notifications_on or user.mail_export_on:
            raise ValueError(
                "Disable author newsletters and mail exports before import"
            )
        term_maps = {}
        for key, model in [("categories", Category), ("tags", Tag)]:
            term_maps[key] = {}
            for record in bundle[key]:
                obj = model(
                    owner=user,
                    name=record["name"],
                    slug=record["slug"],
                    description=record["description"],
                )
                obj.full_clean()
                obj.save()
                term_maps[key][record["source_id"]] = obj
        posts = {}
        for key, model in [("posts", Post), ("pages", Page)]:
            for record in bundle[key]:
                values = dict(
                    owner=user,
                    title=record["title"],
                    slug=record["slug"],
                    body=record["body"],
                )
                if key == "posts":
                    values.update(
                        published_at=record["published_at"],
                        broadcasted_at=timezone.now(),
                    )
                else:
                    values["is_hidden"] = False
                obj = model(**values)
                obj.full_clean()
                obj.save()
                times = {
                    field: timestamp(record.get(source))
                    for field, source in [
                        ("created_at", "created_gmt"),
                        ("updated_at", "modified_gmt"),
                    ]
                }
                times = {
                    field: value for field, value in times.items() if value is not None
                }
                if times:
                    model.objects.filter(pk=obj.pk).update(**times)
                if key == "posts":
                    obj.categories.set(
                        term_maps["categories"][i] for i in record["category_ids"]
                    )
                    obj.tags.set(term_maps["tags"][i] for i in record["tag_ids"])
                    posts[record["source_id"]] = obj
        comment_ids = set()
        for record in bundle["comments"]:
            if record["source_id"] <= 0 or record["source_id"] in comment_ids:
                raise ValueError("Invalid/duplicate WordPress comment ID")
            comment_ids.add(record["source_id"])
            obj = Comment(
                id=record["source_id"],
                post=posts[record["post_source_id"]],
                body=record["body"],
                name=record["name"],
                email=record["email"] or None,
                is_approved=record["approved"],
                is_author=record["is_author"],
            )
            obj.full_clean()
            obj.save(force_insert=True)
            when = timestamp(record["created_gmt"])
            if when:
                Comment.objects.filter(pk=obj.pk).update(created_at=when)
        for record in bundle["media"]:
            obj = Image(
                owner=user,
                name=record["name"],
                slug=record["slug"],
                extension=record["extension"],
                data=(path.parent / record["file"]).read_bytes(),
            )
            obj.full_clean()
            obj.save()
        for sql in connection.ops.sequence_reset_sql(no_style(), [Comment]):
            with connection.cursor() as cursor:
                cursor.execute(sql)
        user.blog_title = bundle["blog_title"]
        user.blog_byline = bundle["blog_byline"]
        user.custom_domain = bundle["target_domain"]
        user.comments_on = True
        user.footer_note = "Subscribe via [RSS](/rss/).\n\nPowered by [mataroa.blog](https://mataroa.blog/)."
        user.save(
            update_fields=[
                "blog_title",
                "blog_byline",
                "custom_domain",
                "comments_on",
                "footer_note",
            ]
        )
    summary["applied"] = True
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    prep = sub.add_parser("prepare")
    for arg in ["xml", "media", "output", "domain"]:
        prep.add_argument("--" + arg, required=True)
    imp = sub.add_parser("import")
    imp.add_argument("bundle")
    imp.add_argument("--owner", default="paige")
    imp.add_argument("--apply", action="store_true")
    imp.add_argument("--sha256")
    args = parser.parse_args()
    if args.action == "prepare":
        bundle = prepare_bundle(args.xml, args.media, args.output, args.domain)
        print(
            json.dumps(
                {
                    key: len(bundle[key])
                    for key in [
                        "posts",
                        "pages",
                        "comments",
                        "categories",
                        "tags",
                        "media",
                    ]
                },
                indent=2,
            )
        )
    else:
        import django

        django.setup()
        print(
            json.dumps(
                import_bundle(args.bundle, args.owner, args.apply, args.sha256),
                indent=2,
            )
        )


if __name__ == "__main__":
    main()
