from django.urls import path

from . import api, views

app_name = "categories"
urlpatterns = [
    path("categories/", views.CategoryIndex.as_view(), name="category_index"),
    path("categories/<slug:slug>/", views.CategoryDetail.as_view(), name="category_detail"),
    path("dashboard/categories/", views.CategoryManage.as_view(), name="manage"),
    path("dashboard/categories/new/", views.CategoryCreate.as_view(), name="create"),
    path("dashboard/categories/<int:pk>/edit/", views.CategoryUpdate.as_view(), name="edit"),
    path("dashboard/categories/<int:pk>/delete/", views.CategoryDelete.as_view(), name="delete"),
    path("api/categories/", api.categories, name="api_categories"),
    path("api/categories/<int:pk>/", api.category, name="api_category"),
    path("api/posts/<slug:slug>/categories/", api.post_categories, name="api_post_categories"),
]
