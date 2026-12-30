import unicodedata
from datetime import timedelta

from django.contrib.auth import login
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.views import LoginView
from django.db import IntegrityError, transaction
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods

from accounts.forms import SignUpForm
from core.ratelimit import allow, client_ip

LOGIN_LIMIT = 5  # per address and username
LOGIN_ADDRESS_LIMIT = 30  # per address, any username
LOGIN_WINDOW = timedelta(minutes=15)
SIGNUP_LIMIT = 5  # per address
SIGNUP_WINDOW = timedelta(hours=1)


def same_name_key(username):
    """One key for every way of writing the same username."""
    return unicodedata.normalize("NFKC", username.strip()).casefold()


class LimitedLoginView(LoginView):
    template_name = "accounts/login.html"

    def post(self, request, *args, **kwargs):
        ip = client_ip(request)
        username = request.POST.get("username", "")
        # Counted before the password is checked.
        if not (
            allow(("login-ip", ip), LOGIN_ADDRESS_LIMIT, LOGIN_WINDOW)
            and allow(("login", ip, same_name_key(username)), LOGIN_LIMIT, LOGIN_WINDOW)
        ):
            form = AuthenticationForm(request, initial={"username": username})
            context = self.get_context_data(form=form, limited=True)
            return self.render_to_response(context, status=429)
        return super().post(request, *args, **kwargs)


@sensitive_post_parameters()
@never_cache
@require_http_methods(["GET", "HEAD", "POST"])
def signup(request):
    if request.method != "POST":
        return render(request, "accounts/signup.html", {"form": SignUpForm()})

    if not allow(("signup", client_ip(request)), SIGNUP_LIMIT, SIGNUP_WINDOW):
        form = SignUpForm(initial={"username": request.POST.get("username", "")})
        context = {"form": form, "limited": True}
        return render(request, "accounts/signup.html", context, status=429)

    form = SignUpForm(request.POST)
    if form.is_valid():
        try:
            with transaction.atomic():
                user = form.save()
        except IntegrityError:
            # Someone else took the name after the form checked it.
            form.add_error("username", "That username is taken.")
        else:
            login(request, user)
            return redirect("home")
    return render(request, "accounts/signup.html", {"form": form})
