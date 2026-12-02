from django.contrib import messages
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.utils.cache import patch_cache_control, patch_vary_headers
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from .forms import LegalPageContentForm
from .kiosk_access import kiosk_access_from_request
from .legal_templates import IMPRINT_TEMPLATE, PRIVACY_TEMPLATE
from .models import LegalPageContent
from .permissions import admin_required, is_admin
from .views import _kiosk_context

LEGAL_PAGES: dict[str, tuple[str, str]] = {
    "impressum": ("Impressum", "imprint_text"),
    "datenschutz": ("Datenschutz", "privacy_text"),
}


def _private_response(response: HttpResponse) -> HttpResponse:
    """Prevent legal content from entering shared caches and vary by access cookie."""
    patch_cache_control(response, private=True, no_store=True)
    patch_vary_headers(response, ("Cookie",))
    return response


@never_cache
@admin_required
def legal_page_settings(request: HttpRequest) -> HttpResponse:
    """Edit the global legal page content and show safe plain-text previews."""
    content = LegalPageContent.objects.filter(pk=1).first() or LegalPageContent(pk=1)
    form = LegalPageContentForm(request.POST or None, instance=content)
    if request.method == "POST" and form.is_valid():
        validated_content = form.save(commit=False)
        persisted, _created = LegalPageContent.objects.get_or_create(pk=1)
        persisted.imprint_text = validated_content.imprint_text
        persisted.privacy_text = validated_content.privacy_text
        persisted.save()
        messages.success(request, "Impressum und Datenschutzhinweise wurden gespeichert.")
        return _private_response(redirect("legal-page-settings"))

    response = render(
        request,
        "billing/legal_page_settings.html",
        {
            "form": form,
            "content": content,
            "imprint_template": IMPRINT_TEMPLATE,
            "privacy_template": PRIVACY_TEMPLATE,
        },
    )
    return _private_response(response)


@never_cache
@require_GET
def legal_page(request: HttpRequest, page_slug: str, kiosk_mode: str | None = None) -> HttpResponse:
    """Render one shared legal page for a global admin or valid camp PIN access."""
    page = LEGAL_PAGES.get(page_slug)
    if page is None:
        raise Http404

    if not is_admin(request.user) and kiosk_access_from_request(request) is None:
        return _private_response(HttpResponse("Gültiger Lagerzugang erforderlich.", status=403))

    title, content_field = page
    content = LegalPageContent.objects.filter(pk=1).first()
    text = str(getattr(content, content_field)) if content is not None else ""
    context = {
        "base_template": "billing/kiosk_base.html" if kiosk_mode else "base.html",
        "title": title,
        "legal_text": text,
        "has_legal_text": bool(text.strip()),
    }
    if kiosk_mode:
        context.update(_kiosk_context(kiosk_mode))
    response = render(
        request,
        "billing/legal_page.html",
        context,
    )
    return _private_response(response)
