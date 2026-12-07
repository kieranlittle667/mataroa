from pathlib import Path


def replace_once(path, old, new):
    file = Path(path)
    content = file.read_text(encoding="utf-8")
    assert content.count(old) == 1, (path, old)
    file.write_text(content.replace(old, new), encoding="utf-8")


replace_once(
    "main/templates/main/dashboard.html",
    """<br><a href="{% url 'page_list' %}">Pages</a>""",
    """<br><a href="{% url 'page_list' %}">Pages</a>
        <br><a href="{% url 'categories:manage' %}">Categories</a>""",
)
replace_once(
    "main/templates/main/post_form.html",
    """        <p>
            <label for="id_body">""",
    """        <fieldset>
            <legend>Categories</legend>
            <p id="categories-help">Optional. Choose one or more categories. <a href="{% url 'categories:manage' %}">Manage categories</a>.</p>
            <div id="categories-errors">{{ form.categories.errors }}</div>
            {{ form.categories }}
            {% if not form.categories.field.queryset.exists %}<p>No categories yet. Create one from the dashboard first.</p>{% endif %}
        </fieldset>

        <p>
            <label for="id_body">""",
)
replace_once(
    "main/templates/main/blog_index.html",
    """<nav>
    {% for page in pages %}""",
    """<nav aria-label="Blog navigation">
    <a href="{% url 'post_search' %}">Search</a> |
    <a href="{% url 'categories:category_index' %}">Categories</a>
    {% if pages %}|{% endif %}
    {% for page in pages %}""",
)
replace_once(
    "main/templates/main/post_detail.html",
    """        <div class="posts-item-body" itemprop="articleBody">""",
    """        {% if post_categories %}
        <nav aria-label="Post categories">
            Categories:
            {% for category in post_categories %}
            <a href="{{ category.get_absolute_url }}">{{ category.name }}</a>{% if not forloop.last %}, {% endif %}
            {% endfor %}
        </nav>
        {% endif %}
        <div class="posts-item-body" itemprop="articleBody">""",
)
