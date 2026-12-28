from django.contrib import admin
from django.contrib.auth.views import LoginView, LogoutView
from django.urls import path
from game import views

urlpatterns = [
    path("admin/", admin.site.urls),
    path("login/", LoginView.as_view(template_name="form.html", redirect_authenticated_user=True)),
    path("logout/", LogoutView.as_view()),
    path("demo/remove/", views.remove_demo),
    path("signup/", views.signup),
    path("", views.home),
    path("finish/<int:pk>/", views.finish),
    path("delete/<int:pk>/", views.delete),
] + [
    route
    for kind in ("skill", "boss", "quest")
    for route in (
        path(f"{kind}/", views.edit, {"kind": kind}),
        path(f"{kind}/<int:pk>/", views.edit, {"kind": kind}),
        path(f"{kind}/<int:pk>/delete/", views.delete, {"kind": kind}),
    )
]
