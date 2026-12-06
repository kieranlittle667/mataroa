from pathlib import Path


def replace_once(path, old, new):
    file = Path(path)
    content = file.read_text(encoding="utf-8")
    assert content.count(old) == 1, (path, old)
    file.write_text(content.replace(old, new), encoding="utf-8")


replace_once(
    "main/templates/main/dashboard.html",
    """<br><a href="{% url 'categories:manage' %}">Categories</a>""",
    """<br><a href="{% url 'categories:manage' %}">Categories</a>
        <br><a href="{% url 'posttags:manage' %}">Tags</a>""",
)

replace_once(
    "main/templates/main/post_form.html",
    """        <p>
            <label for="id_body">""",
    """        <fieldset>
            <legend>Tags</legend>
            <p id="tags-help">Optional. Choose one or more tags. <a href="{% url 'posttags:manage' %}">Manage tags</a>.</p>
            <div id="tags-errors">{{ form.tags.errors }}</div>
            {{ form.tags }}
            {% if not form.tags.field.queryset.exists %}<p>No tags yet. Create one from the dashboard first.</p>{% endif %}
        </fieldset>

        <p>
            <label for="id_body">""",
)

replace_once(
    "main/templates/main/blog_index.html",
    """<a href="{% url 'categories:category_index' %}">Categories</a>""",
    """<a href="{% url 'categories:category_index' %}">Categories</a> |
    <a href="{% url 'posttags:tag_index' %}">Tags</a>""",
)

replace_once(
    "main/templates/main/post_detail.html",
    """        <div class="posts-item-body" itemprop="articleBody">""",
    """        {% if post_tags %}
        <nav aria-label="Post tags">
            Tags:
            {% for tag in post_tags %}
            <a href="{{ tag.get_absolute_url }}">{{ tag.name }}</a>{% if not forloop.last %}, {% endif %}
            {% endfor %}
        </nav>
        {% endif %}
        <div class="posts-item-body" itemprop="articleBody">""",
)
