"""
Tutor plugin: no one uses the platform before activating their account.

Open edX already refuses to log in an account that isn't active (the login
answers "inactive-user" and sends the activation email again), but the
registration view logs the new user in right away, so they could use the LMS
and Campus until they logged out.

A middleware in the LMS closes the session of any inactive user:

- At registration: the account is created and the activation email sent, but
  the session and the logged-in cookies (`edxloggedin`, `edx-user-info`, the
  `edx-jwt` ones, which Campus reads) are dropped, and the authn MFE is sent to
  Campus' "Activa tu cuenta" page (`CAMPUS_WEB_URL/activa-tu-cuenta`) instead of
  the `next` of the registration.
- On any other request, for sessions opened before this plugin: the request
  goes on as anonymous (pages ask to log in, APIs answer 401) and the cookies
  are dropped.

The activation link (/activate/<key>) works without a session: it activates the
account and sends the user to the MFE login with an "account activated" notice.

It lives in the settings module itself, like campusweb.py's redirects: no code
in the openedx image, only `make config` (or `make update` the first time).
"""
from tutor import hooks

hooks.Filters.ENV_PATCHES.add_items(
    [
        (
            "openedx-lms-common-settings",
            """
import json as _campus_json


class CampusRequireActiveAccountMiddleware:
    ACTIVATION_PAGE = "{{ CAMPUS_WEB_URL.rstrip('/') }}/activa-tu-cuenta"

    def __init__(self, get_response):
        self.get_response = get_response

    def process_view(self, request, view_func, view_args, view_kwargs):
        # AuthenticationMiddleware already ran: an old session of an inactive
        # user goes on as anonymous.
        if self._is_inactive(request):
            self._logout(request)
        return None

    def __call__(self, request):
        response = self.get_response(request)
        # The registration view logs the new user in during the request.
        if self._is_inactive(request):
            self._logout(request)
        if getattr(request, "_campus_inactive_logout", False):
            self._drop_cookies(response)
            self._redirect_to_activation_page(response)
        return response

    @staticmethod
    def _is_inactive(request):
        user = getattr(request, "user", None)
        return bool(user is not None and user.is_authenticated and not user.is_active)

    @staticmethod
    def _logout(request):
        from django.contrib.auth import logout

        logout(request)
        request._campus_inactive_logout = True

    @staticmethod
    def _drop_cookies(response):
        from django.conf import settings
        from openedx.core.djangoapps.user_authn.cookies import delete_logged_in_cookies

        delete_logged_in_cookies(response)
        response.delete_cookie(
            settings.SESSION_COOKIE_NAME,
            path=settings.SESSION_COOKIE_PATH,
            domain=settings.SESSION_COOKIE_DOMAIN,
        )

    def _redirect_to_activation_page(self, response):
        # The authn MFE follows the "redirect_url" of a successful registration.
        if (
            response.status_code != 200
            or getattr(response, "streaming", False)
            or response.has_header("Content-Encoding")
            or "json" not in response.get("Content-Type", "")
        ):
            return
        try:
            data = _campus_json.loads(response.content)
        except ValueError:
            return
        if isinstance(data, dict) and "redirect_url" in data:
            data["redirect_url"] = self.ACTIVATION_PAGE
            response.content = _campus_json.dumps(data)
            # CommonMiddleware, inside this one, may have set it already.
            if response.has_header("Content-Length"):
                response["Content-Length"] = str(len(response.content))


MIDDLEWARE.insert(0, __name__ + ".CampusRequireActiveAccountMiddleware")
""",
        ),
    ]
)
