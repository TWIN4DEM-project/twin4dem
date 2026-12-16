"""Configure the Django site and OAuth social apps from environment variables.

Deployments call this after migrations so ``Site(id=SITE_ID)`` matches the
configured host and Google/Microsoft ``SocialApp`` records stay synchronized
with cluster secrets on fresh or re-migrated databases.
"""

from dataclasses import dataclass
import os

from allauth.socialaccount.models import SocialApp
from django.conf import settings as dj_settings
from django.contrib.sites.models import Site
from django.db import transaction

SITE_DOMAIN_ENV = "TWIN4DEM_BACKEND_SITE_DOMAIN"
SITE_NAME_ENV = "TWIN4DEM_BACKEND_SITE_NAME"

GOOGLE_ID_ENV = "TWIN4DEM_BACKEND_GOOGLE_CLIENT_ID"
GOOGLE_SECRET_ENV = "TWIN4DEM_BACKEND_GOOGLE_CLIENT_SECRET"
MICROSOFT_ID_ENV = "TWIN4DEM_BACKEND_MICROSOFT_CLIENT_ID"
MICROSOFT_SECRET_ENV = "TWIN4DEM_BACKEND_MICROSOFT_CLIENT_SECRET"
MICROSOFT_TENANT_ENV = "TWIN4DEM_BACKEND_MICROSOFT_TENANT"


@dataclass(frozen=True)
class _ProviderSpec:
    provider: str
    name: str
    id_env: str
    secret_env: str
    tenant_env: str = ""


_PROVIDERS = (
    _ProviderSpec("google", "Google", GOOGLE_ID_ENV, GOOGLE_SECRET_ENV),
    _ProviderSpec(
        "microsoft",
        "Microsoft",
        MICROSOFT_ID_ENV,
        MICROSOFT_SECRET_ENV,
        MICROSOFT_TENANT_ENV,
    ),
)


@dataclass(frozen=True)
class SocialLoginResult:
    """Outcome of provisioning the site and OAuth social applications.

    :param site_domain: Active ``Site`` domain after synchronization, or
        ``None`` when no site record exists for ``SITE_ID``.
    :param configured_providers: Provider IDs created or updated from complete
        client credentials.
    :param skipped_providers: Provider IDs left untouched because either the
        client ID or secret was missing.
    """

    site_domain: str | None
    configured_providers: tuple[str, ...]
    skipped_providers: tuple[str, ...]


def ensure_social_logins() -> SocialLoginResult:
    """Update the configured ``Site`` and Google/Microsoft ``SocialApp`` rows.

    The site is updated only when ``TWIN4DEM_BACKEND_SITE_DOMAIN`` is set. The
    ``Site.name`` is truncated to the field's maximum length when a domain or
    configured name exceeds it. Each provider is updated in place and linked to
    ``SITE_ID`` only when both its client ID and secret are set, so partial or
    local environments skip missing entries safely.

    :returns: Summary of the synchronized site domain and provider outcomes.
    """
    with transaction.atomic():
        site = _sync_site()
        outcomes = {spec.provider: _sync_provider(spec, site) for spec in _PROVIDERS}
    configured = tuple(name for name, ok in outcomes.items() if ok)
    skipped = tuple(name for name, ok in outcomes.items() if not ok)
    domain = site.domain if site is not None else None
    return SocialLoginResult(domain, configured, skipped)


def _sync_site() -> Site | None:
    domain = os.getenv(SITE_DOMAIN_ENV, "").strip()
    if not domain:
        return Site.objects.filter(pk=dj_settings.SITE_ID).first()
    max_length = Site._meta.get_field("name").max_length
    name = (os.getenv(SITE_NAME_ENV, "").strip() or domain)[:max_length]
    site, _ = Site.objects.update_or_create(
        pk=dj_settings.SITE_ID, defaults={"domain": domain, "name": name}
    )
    return site


def _sync_provider(spec: _ProviderSpec, site: Site | None) -> bool:
    client_id = os.getenv(spec.id_env, "").strip()
    secret = os.getenv(spec.secret_env, "").strip()
    if not client_id or not secret:
        return False
    app = _upsert_app(spec, client_id, secret)
    if site is not None:
        app.sites.add(site)
    return True


def _upsert_app(spec: _ProviderSpec, client_id: str, secret: str) -> SocialApp:
    pk = (
        SocialApp.objects.filter(provider=spec.provider)
        .values_list("pk", flat=True)
        .order_by("pk")
        .first()
    )
    app, _ = SocialApp.objects.update_or_create(
        pk=pk,
        defaults={
            "provider": spec.provider,
            "name": spec.name,
            "client_id": client_id,
            "secret": secret,
            "settings": _provider_settings(spec),
        },
    )
    return app


def _provider_settings(spec: _ProviderSpec) -> dict[str, str]:
    tenant = os.getenv(spec.tenant_env, "").strip() if spec.tenant_env else ""
    return {"tenant": tenant} if tenant else {}
