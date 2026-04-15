"""Email service — send transactional emails via Resend."""

import secrets
from datetime import UTC, datetime, timedelta

import resend

from app.core.config import settings


def generate_verification_token() -> str:
    """Return a URL-safe random token for email verification."""
    return secrets.token_urlsafe(32)


def build_verification_url(token: str) -> str:
    """Build the full frontend URL for the email-verification page."""
    return f"{settings.frontend_base_url}/verify-email?token={token}"


def _verification_html(name: str | None, url: str) -> str:
    """Return the HTML body for the verification email."""
    display_name = name or "there"
    return f"""\
<!DOCTYPE html>
<html lang="en">
<head><meta charset="UTF-8"></head>
<body style="margin:0;padding:0;background:#f4f4f5;font-family:'Inter',Helvetica,Arial,sans-serif;">
  <table width="100%" cellpadding="0" cellspacing="0" style="background:#f4f4f5;padding:40px 0;">
    <tr><td align="center">
      <table width="480" cellpadding="0" cellspacing="0" style="background:#ffffff;border-radius:12px;overflow:hidden;box-shadow:0 1px 3px rgba(0,0,0,0.08);">
        <!-- header -->
        <tr>
          <td style="background:linear-gradient(135deg,#6366f1,#8b5cf6);padding:32px 40px;">
            <h1 style="margin:0;color:#ffffff;font-size:22px;font-weight:700;letter-spacing:-0.3px;">BILSEN</h1>
            <p style="margin:6px 0 0;color:rgba(255,255,255,0.85);font-size:13px;">Review Automation Platform</p>
          </td>
        </tr>
        <!-- body -->
        <tr>
          <td style="padding:36px 40px 20px;">
            <h2 style="margin:0 0 8px;font-size:20px;color:#18181b;">Verify your email</h2>
            <p style="margin:0 0 24px;font-size:15px;color:#52525b;line-height:1.6;">
              Hi {display_name}, thanks for signing up! Please confirm your email
              address by clicking the button below.
            </p>
            <table cellpadding="0" cellspacing="0"><tr><td>
              <a href="{url}"
                 style="display:inline-block;padding:12px 32px;background:#6366f1;color:#ffffff;
                        font-size:15px;font-weight:600;text-decoration:none;border-radius:8px;">
                Verify Email
              </a>
            </td></tr></table>
            <p style="margin:24px 0 0;font-size:13px;color:#a1a1aa;line-height:1.5;">
              If the button doesn't work, paste this link into your browser:<br/>
              <a href="{url}" style="color:#6366f1;word-break:break-all;">{url}</a>
            </p>
          </td>
        </tr>
        <!-- footer -->
        <tr>
          <td style="padding:20px 40px 28px;border-top:1px solid #f0f0f0;">
            <p style="margin:0;font-size:12px;color:#a1a1aa;">
              This link expires in 24 hours. If you didn't create an account, you can
              safely ignore this email.
            </p>
          </td>
        </tr>
      </table>
    </td></tr>
  </table>
</body>
</html>"""


def send_verification_email(to_email: str, name: str | None, token: str) -> None:
    """Send a verification email via Resend.

    Silently skips sending when no API key is configured (local dev).
    """
    if not settings.resend_api_key:
        # Dev mode — just log the verification URL
        import logging
        url = build_verification_url(token)
        logging.getLogger(__name__).warning(
            "RESEND_API_KEY not set — verification URL: %s", url,
        )
        return

    import logging
    resend.api_key = settings.resend_api_key

    url = build_verification_url(token)

    try:
        resend.Emails.send(
            {
                "from": settings.email_from,
                "to": [to_email],
                "subject": "Verify your email — BILSEN",
                "html": _verification_html(name, url),
            }
        )
    except Exception as exc:
        logging.getLogger(__name__).error(
            "Failed to send verification email to %s: %s — verification URL: %s",
            to_email, exc, url,
        )
