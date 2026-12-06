from django.urls import path

from . import api, views

app_name = "posttags"
urlpatterns = [
    path("tags/", views.TagIndex.as_view(), name="tag_index"),
    path("tags/<slug:slug>/", views.TagDetail.as_view(), name="tag_detail"),
    path("dashboard/tags/", views.TagManage.as_view(), name="manage"),
    path("dashboard/tags/new/", views.TagCreate.as_view(), name="create"),
    path("dashboard/tags/<int:pk>/edit/", views.TagUpdate.as_view(), name="edit"),
    path("dashboard/tags/<int:pk>/delete/", views.TagDelete.as_view(), name="delete"),
    path("api/tags/", api.tags, name="api_tags"),
    path("api/tags/<int:pk>/", api.tag, name="api_tag"),
    path("api/posts/<slug:slug>/tags/", api.post_tags, name="api_post_tags"),
]
