"""Last look at a finished request, whichever way its text got there."""

from __future__ import annotations

from app.ai.pseudonymizer import excerpt_at
from app.domain.ai_models import AiRequest, PrivacyRisk
from app.governance.contact_scrub import EMAIL_RE, PHONE_RE, normalize_width
from app.governance.invisible import clean_unicode


def with_all_risks(request: AiRequest) -> AiRequest:
    """The request with everything listed that masking left behind.

    It repeats only checks that ordinary text and the request templates can never fail.
    """
    found = list(request.risks)
    for message in request.body.get("messages", []):
        content = message.get("content")
        parts = [content] if isinstance(content, str) else [p.get("text") or "" for p in content]
        for text in parts:
            norm = normalize_width(text)
            for pattern in (EMAIL_RE, PHONE_RE):
                found += [
                    PrivacyRisk(kind="contact", excerpt=excerpt_at(text, m.start()))
                    for m in pattern.finditer(norm)
                    # Already listed under the message it stands in.
                    if not any(text[m.start() : m.end()] in k.excerpt for k in request.risks)
                ]
            clean = clean_unicode(text)
            if clean != text:
                pairs = enumerate(zip(text, clean, strict=False))
                at = next((i for i, (a, b) in pairs if a != b), len(clean))
                found.append(PrivacyRisk(kind="invisible", excerpt=excerpt_at(text, at)))
    return request.model_copy(update={"risks": tuple(dict.fromkeys(found))})
