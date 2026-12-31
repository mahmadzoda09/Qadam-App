"""Progressive Web App endpoints: manifest, service worker, offline page.

The service worker must be served from the site root so its scope covers
every page; it is a template so precached static URLs follow STATIC_URL.
"""
from django.http import JsonResponse
from django.shortcuts import render
from django.templatetags.static import static
from django.urls import reverse
from django.views.decorators.cache import cache_control

# Bump when sw.js or the precached files change, so phones drop old caches.
SW_VERSION = "13"


def manifest(request):
    today_url = reverse("tracker:today")
    data = {
        "name": "Qadam — трекер привычек",
        "short_name": "Qadam",
        "description": "Отмечайте привычки одним касанием и следите за прогрессом.",
        "lang": "ru",
        "id": "/",
        "start_url": today_url,
        "scope": "/",
        "display": "standalone",
        "orientation": "portrait",
        "background_color": "#F5F6F8",
        "theme_color": "#4C5FE0",
        "icons": [
            {"src": static("icons/icon-192.png"), "sizes": "192x192", "type": "image/png", "purpose": "any"},
            {"src": static("icons/icon-512.png"), "sizes": "512x512", "type": "image/png", "purpose": "any"},
            {"src": static("icons/maskable-512.png"), "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        ],
        "shortcuts": [
            {"name": "Сегодня", "url": today_url},
            {"name": "Трекер месяца", "url": reverse("tracker:index")},
            {"name": "Отчёт", "url": reverse("tracker:reports_index")},
        ],
    }
    response = JsonResponse(data, json_dumps_params={"ensure_ascii": False})
    response["Content-Type"] = "application/manifest+json"
    return response


@cache_control(no_cache=True, max_age=0)
def service_worker(request):
    context = {
        "version": SW_VERSION,
        "offline_url": reverse("offline"),
        "static_prefix": static(""),
        "precache": [
            static("css/app.css"),
            static("js/theme.js"),
            static("js/pwa.js"),
            static("js/today.js"),
            static("icons/icon-192.png"),
            static("icons/favicon.svg"),
        ],
    }
    return render(request, "pwa/sw.js", context, content_type="application/javascript")


def offline(request):
    return render(request, "pwa/offline.html")
