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
            <div id="tag-search-controls" hidden>
                <p>
                    <label for="tag-search">Search tags</label><br>
                    <input type="search" id="tag-search" autocomplete="off" aria-controls="id_tags" aria-describedby="tag-search-help">
                    <button type="button" id="tag-search-clear">Clear tag search</button>
                </p>
                <p id="tag-search-help">Search by tag name. Selected tags stay visible. Clear search to show all tags. Press Escape to clear search.</p>
                <p id="tag-search-status" role="status" aria-live="polite" aria-atomic="true"></p>
            </div>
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

replace_once(
    "main/templates/main/post_form.html",
    """{% include "assets/make-draft-button.js" %}""",
    """{% include "assets/make-draft-button.js" %}
    {% include "posttags/tag-selector.js" %}""",
)
