"""Offline WXR preparation must fail closed for unsupported privacy and paths."""

import io
import tarfile
import tempfile
import unittest
from pathlib import Path

from selfhost.wordpress_import import prepare_bundle


class PreparationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.xml = self.root / "export.xml"
        self.tar = self.root / "media.tar"
        self.xml.write_text(
            '<rss xmlns:wp="http://wordpress.org/export/1.2/"><channel><title>Synthetic</title><wp:base_blog_url>https://old.example.org</wp:base_blog_url></channel></rss>'
        )
        with tarfile.open(self.tar, "w"):
            pass

    def prepare(self):
        return prepare_bundle(
            self.xml, self.tar, self.root / "bundle", "new.example.org"
        )

    def test_protected_posts_are_refused(self):
        xml = self.xml.read_text().replace(
            "</channel>",
            "<item><wp:post_type>post</wp:post_type><wp:post_id>1</wp:post_id><wp:post_password>synthetic</wp:post_password></item></channel>",
        )
        self.xml.write_text(xml)
        with self.assertRaisesRegex(ValueError, "Password-protected"):
            self.prepare()

    def test_invalid_attachment_id_is_refused_before_writing_media(self):
        xml = self.xml.read_text().replace(
            "</channel>",
            "<item><wp:post_type>attachment</wp:post_type><wp:post_id>../../escape</wp:post_id></item></channel>",
        )
        self.xml.write_text(xml)
        with self.assertRaisesRegex(ValueError, "positive numeric"):
            self.prepare()

    def test_unsafe_tar_entry_is_refused(self):
        with tarfile.open(self.tar, "w") as archive:
            member = tarfile.TarInfo("../escape.jpg")
            member.size = 1
            archive.addfile(member, io.BytesIO(b"x"))
        with self.assertRaisesRegex(ValueError, "Unsafe archive"):
            self.prepare()

    def test_entities_are_refused(self):
        self.xml.write_text('<!DOCTYPE rss [<!ENTITY unsafe "text">]><rss/>')
        with self.assertRaisesRegex(ValueError, "DTD/entity"):
            self.prepare()
