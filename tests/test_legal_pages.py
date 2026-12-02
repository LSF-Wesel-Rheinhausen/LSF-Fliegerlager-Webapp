import json

import pytest
from django.contrib.auth.models import Group
from django.http import HttpResponse
from django.urls import reverse

from billing.kiosk_access import KIOSK_ACCESS_COOKIE_NAME, set_kiosk_access_cookie
from billing.models import CampKioskAccess, LegalPageContent
from billing.permissions import ADMIN_GROUP, EDITOR_GROUP
from tests.factories import CampFactory, SuperUserFactory, UserFactory


def _set_valid_access_cookie(client):
    camp = CampFactory(is_active=True)
    access = CampKioskAccess.objects.create(camp=camp)
    access.set_pin("864208")
    access.save()
    _issue_cookie(client, access)
    return access


def _issue_cookie(client, access):
    response = HttpResponse()
    set_kiosk_access_cookie(response, access)
    client.cookies[KIOSK_ACCESS_COOKIE_NAME] = response.cookies[KIOSK_ACCESS_COOKIE_NAME].value


@pytest.mark.django_db
def test_legal_page_content_loads_as_empty_fixed_singleton():
    content = LegalPageContent.load()

    assert content.pk == 1
    assert content.imprint_text == ""
    assert content.privacy_text == ""
    assert LegalPageContent.load().pk == 1


@pytest.mark.django_db
def test_only_global_admin_can_edit_and_templates_are_not_published_automatically(client):
    editor = UserFactory()
    editor.groups.add(Group.objects.create(name=EDITOR_GROUP))
    client.force_login(editor)

    response = client.get(reverse("legal-page-settings"))

    assert response.status_code == 302
    assert LegalPageContent.objects.count() == 0
    response = client.post(
        reverse("legal-page-settings"),
        {"imprint_text": "unbefugt", "privacy_text": "unbefugt"},
    )
    assert response.status_code == 302
    assert LegalPageContent.objects.count() == 0

    admin = SuperUserFactory()
    client.force_login(admin)
    response = client.get(reverse("legal-page-settings"))

    assert response.status_code == 200
    assert "Impressum-Beispiel übernehmen".encode() in response.content
    assert "Datenschutz-Beispiel übernehmen".encode() in response.content
    assert b"Die Fliegerlager-App ist eine webbasierte Anwendung" in response.content
    assert b"Art. 6 Abs. 1 lit. b DSGVO" in response.content
    assert b"30 Tagen" in response.content
    assert "keine vorausgefüllten".encode() not in response.content
    assert b"Zuletzt ge" not in response.content
    assert LegalPageContent.objects.count() == 0

    unpublished = client.get(reverse("legal-page", kwargs={"page_slug": "datenschutz"}))
    assert unpublished.status_code == 200
    assert "Diese Seite ist noch nicht veröffentlicht".encode() in unpublished.content
    assert LegalPageContent.objects.count() == 0


@pytest.mark.django_db
def test_global_admin_saves_plain_text_and_public_view_escapes_it(client):
    admin = SuperUserFactory()
    client.force_login(admin)
    response = client.post(
        reverse("legal-page-settings"),
        {
            "imprint_text": "Anbieter\n<script>alert('no')</script>",
            "privacy_text": "Hinweise\nPlatzhalter [HOSTER]",
        },
    )

    assert response.status_code == 302
    content = LegalPageContent.objects.get(pk=1)
    assert content.imprint_text == "Anbieter\n<script>alert('no')</script>"
    assert content.privacy_text == "Hinweise\nPlatzhalter [HOSTER]"
    assert content.updated_at is not None

    response = client.get(reverse("legal-page", kwargs={"page_slug": "impressum"}))

    assert response.status_code == 200
    assert b"&lt;script&gt;alert(&#x27;no&#x27;)&lt;/script&gt;" in response.content
    assert b"<script>alert('no')</script>" not in response.content
    assert "no-store" in response.headers["Cache-Control"]
    assert "private" in response.headers["Cache-Control"]
    assert "Cookie" in response.headers["Vary"]


@pytest.mark.django_db
def test_legal_editor_rejects_unbounded_text(client):
    client.force_login(SuperUserFactory())

    response = client.post(
        reverse("legal-page-settings"),
        {"imprint_text": "x" * 100_001, "privacy_text": ""},
    )

    assert response.status_code == 200
    assert "imprint_text" in response.context["form"].errors
    assert LegalPageContent.objects.count() == 0


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("route_name", "mode"),
    [("kiosk-legal-page", "private"), ("central-kiosk-legal-page", "central")],
)
def test_kiosk_legal_pages_require_valid_pin_access_and_render_shared_content(client, route_name, mode):
    access = _set_valid_access_cookie(client)
    content = LegalPageContent.load()
    content.privacy_text = "Installation [BETREIBER]\n<script>alert('no')</script>"
    content.save()

    response = client.get(reverse(route_name, kwargs={"page_slug": "datenschutz"}))

    assert response.status_code == 200
    assert b"Installation [BETREIBER]" in response.content
    assert b"&lt;script&gt;alert(&#x27;no&#x27;)&lt;/script&gt;" in response.content
    assert b"<script>alert('no')</script>" not in response.content
    assert "no-store" in response.headers["Cache-Control"]
    assert "private" in response.headers["Cache-Control"]
    surface = "central" if mode == "central" else "kiosk"
    assert response.context["pwa_surface"] == surface
    assert response.context["pwa_manifest_url"] == reverse(f"pwa-manifest-{surface}")
    worker_url = reverse(f"pwa-worker-{surface}")
    assert response.context["pwa_worker_url"] == worker_url
    expected_scope = "/central/kiosk/" if mode == "central" else "/kiosk/"
    expected_start_url = expected_scope
    assert response.context["pwa_worker_scope"] == expected_scope
    assert f'data-pwa-scope="{expected_scope}"'.encode() in response.content
    assert f'data-pwa-worker="{worker_url}"'.encode() in response.content
    manifest_response = client.get(response.context["pwa_manifest_url"])
    assert json.loads(manifest_response.content)["start_url"] == expected_start_url
    worker_response = client.get(response.context["pwa_worker_url"])
    assert worker_response["Service-Worker-Allowed"] == expected_scope
    assert response.context["kiosk_urls"]["home"] == reverse(
        "central-kiosk-home" if mode == "central" else "kiosk-home"
    )
    login_url = reverse("central-kiosk-login" if mode == "central" else "kiosk-login")
    assert response.context["kiosk_urls"]["login"] == login_url
    assert f'class="brand kiosk-brand" href="{login_url}"'.encode() in response.content
    assert (b"data-kiosk-countdown-root" in response.content) is (mode == "central")
    assert response.context["kiosk_mode"] == mode
    assert CampKioskAccess.objects.get(pk=access.pk).generation == access.generation


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("route_name", "access_path"),
    [
        ("kiosk-legal-page", "/kiosk/access/"),
        ("central-kiosk-legal-page", "/central/kiosk/access/"),
    ],
)
def test_untrusted_and_authenticated_non_admin_users_are_sent_through_pin_challenge(client, route_name, access_path):
    CampFactory(is_active=True)
    path = reverse(route_name, kwargs={"page_slug": "impressum"})
    response = client.get(path)
    assert response.status_code == 302
    assert response["Location"].startswith(f"{access_path}?next=")

    editor = UserFactory()
    editor.groups.add(Group.objects.create(name=EDITOR_GROUP))
    client.force_login(editor)
    response = client.get(path)
    assert response.status_code == 302
    assert response["Location"].startswith(f"{access_path}?next=")

    response = client.post(path, {"imprint_text": "unbefugt"})
    assert response.status_code == 403
    assert LegalPageContent.objects.count() == 0

    public_path = reverse("legal-page", kwargs={"page_slug": "impressum"})
    assert client.get(public_path).status_code == 403


@pytest.mark.django_db
def test_kiosk_legal_access_is_revoked_and_expires_with_existing_cookie_rules(client, settings):
    access = _set_valid_access_cookie(client)
    path = reverse("kiosk-legal-page", kwargs={"page_slug": "impressum"})
    assert client.get(path).status_code == 200

    access.revoke_all()
    access.save()
    revoked_response = client.get(path)
    assert revoked_response.status_code == 302
    assert revoked_response["Location"].startswith("/kiosk/access/?next=")

    access.set_pin("864208")
    access.save()
    _issue_cookie(client, access)
    settings.KIOSK_ACCESS_COOKIE_AGE = -1
    expired_response = client.get(path)
    assert expired_response.status_code == 302
    assert expired_response["Location"].startswith("/kiosk/access/?next=")


@pytest.mark.django_db
def test_only_global_admin_can_bypass_kiosk_pin_for_legal_pages(client):
    CampFactory(is_active=True)
    user = UserFactory()
    admin_group = Group.objects.create(name=ADMIN_GROUP)
    user.groups.add(admin_group)
    client.force_login(user)

    response = client.get(reverse("central-kiosk-legal-page", kwargs={"page_slug": "impressum"}))

    assert response.status_code == 200
    assert "no-store" in response.headers["Cache-Control"]


@pytest.mark.django_db
def test_legal_page_slug_is_restricted_and_content_cannot_be_changed_by_get(client):
    admin = SuperUserFactory()
    client.force_login(admin)
    content = LegalPageContent.load()
    content.imprint_text = "Gespeichert"
    content.save()

    assert client.get(reverse("legal-page", kwargs={"page_slug": "nicht-erlaubt"})).status_code == 404
    assert client.get(reverse("legal-page", kwargs={"page_slug": "impressum"})).status_code == 200
    assert client.get(reverse("legal-page", kwargs={"page_slug": "impressum"})).status_code == 200
    assert LegalPageContent.objects.get(pk=1).imprint_text == "Gespeichert"
