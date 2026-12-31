"""Registration, login and logout views."""
from django.contrib.auth import login
from django.contrib.auth.views import LoginView, LogoutView
from django.shortcuts import redirect, render

from .forms import LoginForm, RegisterForm


def register(request):
    """Create an account and log the new user in."""
    if request.user.is_authenticated:
        return redirect("tracker:index")
    form = RegisterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)
        return redirect("tracker:index")
    return render(request, "accounts/register.html", {"form": form})


class StyledLoginView(LoginView):
    """Login page using the styled form."""

    template_name = "accounts/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True


class StyledLogoutView(LogoutView):
    """Logout (POST only, as in Django 5)."""
