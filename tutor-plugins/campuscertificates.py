"""
Tutor plugin: web certificates (HTML view) in the LMS and Studio.

- FEATURES["CERTIFICATES_HTML_VIEW"]: authors configure and activate certificates in Studio
  (Settings > Certificates) and learners get /certificates/<uuid>.
- FEATURES["CUSTOM_CERTIFICATE_TEMPLATES_ENABLED"]: without it Open edX ignores the
  CertificateTemplate rows (our Campus template).
- On every `do init`, seeds the HTML view configuration, the template and the waffle switch
  `certificates.auto_certificate_generation` (certificates are issued when a learner passes).

The code lives in src/openedx-campus-certificates (an `openedx-*` directory, so Tutor installs
it in the image by itself, like openedx-course-payments). The flags only need `make config`;
changes to the plugin's code need a new openedx image.
"""
from tutor import hooks

_FEATURES = """
FEATURES["CERTIFICATES_HTML_VIEW"] = True
FEATURES["CUSTOM_CERTIFICATE_TEMPLATES_ENABLED"] = True
"""

hooks.Filters.ENV_PATCHES.add_items(
    [
        ("openedx-lms-common-settings", _FEATURES),
        ("openedx-cms-common-settings", _FEATURES),
    ]
)

# Idempotent, so it is safe on every init.
hooks.Filters.CLI_DO_INIT_TASKS.add_item(
    ("lms", "./manage.py lms campus_certificates --accent-color '{{ INDIGO_PRIMARY_COLOR }}'")
)
