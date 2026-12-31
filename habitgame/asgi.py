"""ASGI config for habitgame."""
import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "habitgame.settings")

application = get_asgi_application()
