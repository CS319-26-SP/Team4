# Email Service — Setup & Adding New Templates

## Overview

BILSEN uses [Resend](https://resend.com) to send transactional emails. All email
logic lives in `app/utils/email.py`.

---

## Environment Variables

| Variable | Description | Example |
|----------|-------------|---------|
| `RESEND_API_KEY` | API key from resend.com/api-keys | `re_xxxx...` |
| `EMAIL_FROM` | Sender address (must match a verified domain, or use `onboarding@resend.dev` on free tier) | `onboarding@resend.dev` |

These are set in the root `.env` file and loaded via `app/core/config.py`.

### Free Tier Limitations

- **Sender**: Must be `onboarding@resend.dev`
- **Recipient**: Can only send to the email registered on your Resend account
- **Volume**: 100 emails/day, 3,000 emails/month

### Production (Custom Domain)

1. Add your domain at resend.com/domains
2. Add the DNS records (DKIM, SPF, DMARC) to your domain provider
3. Wait for verification (usually < 5 minutes)
4. Update `EMAIL_FROM` to use your domain: `BILSEN <noreply@yourdomain.com>`

---

## Architecture

```
backend/app/utils/email.py          # All email functions live here
backend/app/core/config.py          # RESEND_API_KEY, EMAIL_FROM settings
backend/app/api/v1/auth/service.py  # Calls send_verification_email()
```

### Key Functions

| Function | Purpose |
|----------|---------|
| `generate_verification_token()` | Creates a URL-safe random token |
| `build_verification_url(token)` | Builds the frontend verification link |
| `send_verification_email(to, name, token)` | Sends the verification email |

---

## Adding a New Email Template

Follow these steps to add a new transactional email (e.g., password reset,
invitation, submission notification).

### Step 1 — Create the HTML builder

Add a private function in `app/utils/email.py` that returns the HTML body.
Follow the existing pattern — use inline CSS for email client compatibility.

```python
def _password_reset_html(name: str | None, url: str) -> str:
    """Return the HTML body for the password-reset email."""
    display_name = name or "there"
    return f"""\
<!DOCTYPE html>
<html lang="en">
<head><meta charset="UTF-8"></head>
<body style="margin:0;padding:0;background:#f4f4f5;font-family:'Inter',Helvetica,Arial,sans-serif;">
  <table width="100%" cellpadding="0" cellspacing="0" style="background:#f4f4f5;padding:40px 0;">
    <tr><td align="center">
      <table width="480" cellpadding="0" cellspacing="0"
             style="background:#ffffff;border-radius:12px;overflow:hidden;
                    box-shadow:0 1px 3px rgba(0,0,0,0.08);">
        <!-- header -->
        <tr>
          <td style="background:linear-gradient(135deg,#6366f1,#8b5cf6);padding:32px 40px;">
            <h1 style="margin:0;color:#fff;font-size:22px;font-weight:700;">BILSEN</h1>
            <p style="margin:6px 0 0;color:rgba(255,255,255,0.85);font-size:13px;">
              Review Automation Platform
            </p>
          </td>
        </tr>
        <!-- body -->
        <tr>
          <td style="padding:36px 40px 20px;">
            <h2 style="margin:0 0 8px;font-size:20px;color:#18181b;">
              Reset your password
            </h2>
            <p style="margin:0 0 24px;font-size:15px;color:#52525b;line-height:1.6;">
              Hi {{display_name}}, we received a request to reset your password.
              Click the button below to choose a new one.
            </p>
            <table cellpadding="0" cellspacing="0"><tr><td>
              <a href="{{url}}"
                 style="display:inline-block;padding:12px 32px;background:#6366f1;
                        color:#fff;font-size:15px;font-weight:600;
                        text-decoration:none;border-radius:8px;">
                Reset Password
              </a>
            </td></tr></table>
          </td>
        </tr>
        <!-- footer -->
        <tr>
          <td style="padding:20px 40px 28px;border-top:1px solid #f0f0f0;">
            <p style="margin:0;font-size:12px;color:#a1a1aa;">
              This link expires in 1 hour. If you didn't request this, ignore
              this email.
            </p>
          </td>
        </tr>
      </table>
    </td></tr>
  </table>
</body>
</html>"""
```

### Step 2 — Create the send function

```python
def send_password_reset_email(to_email: str, name: str | None, token: str) -> None:
    """Send a password-reset email via Resend."""
    if not settings.resend_api_key:
        import logging
        url = f"{settings.frontend_base_url}/reset-password?token={token}"
        logging.getLogger(__name__).warning(
            "RESEND_API_KEY not set — reset URL: %s", url,
        )
        return

    import logging
    resend.api_key = settings.resend_api_key
    url = f"{settings.frontend_base_url}/reset-password?token={token}"

    try:
        resend.Emails.send(
            {
                "from": settings.email_from,
                "to": [to_email],
                "subject": "Reset your password — BILSEN",
                "html": _password_reset_html(name, url),
            }
        )
    except Exception as exc:
        logging.getLogger(__name__).error(
            "Failed to send password-reset email to %s: %s", to_email, exc,
        )
```

### Step 3 — Wire it into the service layer

Call the new function from the appropriate service in `app/api/v1/`:

```python
from app.utils.email import send_password_reset_email

# Inside your endpoint/service:
send_password_reset_email(to_email=user.email, name=user.full_name, token=token)
```

### Step 4 — Add the frontend page

1. Create a new page in `frontend/src/pages/` (e.g., `reset-password.js`)
2. Reuse the shared CSS classes from `frontend/src/styles/email.css`
3. Add the route check in `frontend/src/main.js`:

```javascript
if (window.location.pathname === "/reset-password") {
  initResetPasswordPage();
}
```

---

## Email HTML Guidelines

- **Always use inline CSS** — email clients strip `<style>` blocks
- **Use `<table>` layout** — flexbox/grid are not supported in most email clients
- **Keep the BILSEN header consistent** — use the gradient header block from the template above
- **Test in multiple clients** — Gmail, Outlook, Apple Mail all render differently
- **Max width 480–600px** — emails wider than this get clipped in many clients
- **Use web-safe fonts** with fallbacks: `'Inter', Helvetica, Arial, sans-serif`

---

## Current Email Templates

| Template | Subject | Used In |
|----------|---------|---------|
| Email Verification | "Verify your email — BILSEN" | Registration (`auth/service.py`) |

---

## Testing

When `RESEND_API_KEY` is not set, the email functions log the action URL to the
console instead of sending. Check the backend container logs:

```bash
docker logs lpm-backend 2>&1 | grep "verification URL"
```

To test with a real email on the free tier, ensure `RESEND_API_KEY` is set and
send only to the email registered on your Resend account.
