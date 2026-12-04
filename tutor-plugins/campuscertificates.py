"""
Tutor plugin: web certificates (HTML view) in the LMS and Studio.

- FEATURES["CERTIFICATES_HTML_VIEW"]: authors configure and activate certificates in Studio
  (Settings > Certificates) and learners get /certificates/<uuid>.
- FEATURES["CUSTOM_CERTIFICATE_TEMPLATES_ENABLED"]: without it Open edX ignores the
  CertificateTemplate rows (our Campus template).
- On every `do init`, seeds the HTML view configuration, the template and the waffle switch
  `certificates.auto_certificate_generation` (certificates are issued when a learner passes).

CAMPUS_CERTIFICATES_ENABLED (default true) is the on/off switch for the whole feature. Do not
edit it by hand: use `make certificados-on` / `make certificados-off` (`make certificados` shows
the state). Off removes both flags and turns automatic issuing off; issued certificates stay.

The code lives in src/openedx-campus-certificates (an `openedx-*` directory, so Tutor installs
it in the image by itself, like openedx-course-payments). The flags only need `make config`;
changes to the plugin's code need a new openedx image.
"""
from tutor import hooks

hooks.Filters.CONFIG_DEFAULTS.add_items(
    [
        ("CAMPUS_CERTIFICATES_ENABLED", True),
        # Sites, besides the LMS and the public site, that an uploaded design may link to.
        ("CAMPUS_CERTIFICATES_LINK_HOSTS", []),
    ]
)

_FEATURES = """
FEATURES["CERTIFICATES_HTML_VIEW"] = {{ "True" if CAMPUS_CERTIFICATES_ENABLED else "False" }}
FEATURES["CUSTOM_CERTIFICATE_TEMPLATES_ENABLED"] = {{ "True" if CAMPUS_CERTIFICATES_ENABLED else "False" }}
"""

hooks.Filters.ENV_PATCHES.add_items(
    [
        ("openedx-lms-common-settings", _FEATURES),
        ("openedx-cms-common-settings", _FEATURES),
    ]
)

# The designs use the platform's brand color unless the course author picks another one.
hooks.Filters.ENV_PATCHES.add_item(
    (
        "openedx-lms-common-settings",
        'CAMPUS_CERTIFICATES_PRIMARY_COLOR = "{{ INDIGO_PRIMARY_COLOR }}"\n'
        "CAMPUS_CERTIFICATES_LINK_HOSTS = {{ CAMPUS_CERTIFICATES_LINK_HOSTS }}",
    )
)

# Idempotent, so it is safe on every init. With the feature off it only turns automatic issuing off.
hooks.Filters.CLI_DO_INIT_TASKS.add_item(
    (
        "lms",
        "./manage.py lms campus_certificates{% if not CAMPUS_CERTIFICATES_ENABLED %} --disable{% endif %}",
    )
)
