from pathlib import Path
# Small version-specific URL adaptation; fail rather than silently patch a new release.
p = Path('main/models.py')
s = p.read_text()
for old, new in [
    ('{self.username}.{settings.CANONICAL_HOST}', '{self.custom_domain or settings.CANONICAL_HOST}'),
    ('{self.owner.username}.{settings.CANONICAL_HOST}', '{self.owner.custom_domain or settings.CANONICAL_HOST}'),
    ('{self.post.owner.username}.{settings.CANONICAL_HOST}', '{self.post.owner.custom_domain or settings.CANONICAL_HOST}'),
    ('{self.blog_user.username}.{settings.CANONICAL_HOST}', '{self.blog_user.custom_domain or settings.CANONICAL_HOST}'),
]:
    assert old in s, old
    s = s.replace(old,new)
p.write_text(s)
p = Path('main/templates/main/layout.html');s=p.read_text()
old='//{{ request.user.username }}.{{ request.get_host }}'
assert s.count(old)==1
p.write_text(s.replace(old, '/'))

p = Path('main/templates/main/post_detail.html');s=p.read_text()
old='This is a draft post and is accessible to anyone with the link.'
assert s.count(old)==1
p.write_text(s.replace(old, 'This draft is only visible to you while logged in.'))
