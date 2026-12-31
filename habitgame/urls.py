"""Root URL configuration for habitgame."""
from django.contrib import admin
from django.urls import include, path

from . import pwa

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/", include("accounts.urls")),
    path("manifest.webmanifest", pwa.manifest, name="manifest"),
    path("sw.js", pwa.service_worker, name="service_worker"),
    path("offline/", pwa.offline, name="offline"),
    path("", include("tracker.urls")),
]
