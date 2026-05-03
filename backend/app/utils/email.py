"""Email service — all transactional emails sent via Resend."""

import logging
import secrets
from datetime import UTC, datetime

import resend

from app.core.config import settings

log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Tokens
# ---------------------------------------------------------------------------

def generate_verification_token() -> str:
    """Generate a cryptographically secure random token for email verification.

    Uses :func:`secrets.token_urlsafe` to produce a URL-safe, base64-encoded
    token suitable for inclusion in email verification links.

    Returns:
        A 43-character URL-safe random string derived from 32 bytes of entropy.
    """
    return secrets.token_urlsafe(32)


def build_verification_url(token: str) -> str:
    """Construct the full email-verification URL for a given token.

    Combines ``settings.frontend_base_url`` with the ``/verify-email`` path and
    appends the token as a query parameter so the frontend SPA can extract and
    submit it to the verification endpoint.

    Args:
        token: The raw URL-safe token produced by :func:`generate_verification_token`.

    Returns:
        Absolute URL string of the form
        ``<FRONTEND_BASE_URL>/verify-email?token=<token>``.
    """
    return f"{settings.frontend_base_url}/verify-email?token={token}"


def build_reset_url(token: str) -> str:
    """Construct the full password-reset URL for a given token.

    Combines ``settings.frontend_base_url`` with the hash-based
    ``/#/reset-password`` route and appends the token as a query parameter.
    The hash prefix keeps the link compatible with the SPA's client-side router.

    Args:
        token: The raw URL-safe token issued during the forgot-password flow.

    Returns:
        Absolute URL string of the form
        ``<FRONTEND_BASE_URL>/#/reset-password?token=<token>``.
    """
    return f"{settings.frontend_base_url}/#/reset-password?token={token}"


# ---------------------------------------------------------------------------
# Base HTML template
# ---------------------------------------------------------------------------

def _base_html(
    *,
    icon: str,
    headline: str,
    subheadline: str,
    body_html: str,
    cta_text: str | None = None,
    cta_url: str | None = None,
    footer_note: str | None = None,
) -> str:
    """Build the shared HTML email template wrapper around per-email content.

    Renders a fully self-contained, inline-styled HTML document using the R2R
    brand palette (purple gradient header, rounded card, footer). All
    transactional emails use this function so that visual consistency is
    maintained from a single source of truth.

    The CTA button is rendered only when both ``cta_text`` and ``cta_url`` are
    provided.  When ``cta_url`` is given, a plain-text fallback link is also
    appended below the button to handle email clients that block HTML buttons.

    Args:
        icon: A single emoji character displayed in the header badge (e.g. ``"✉️"``).
        headline: Primary heading rendered below the R2R logo (e.g. ``"Verify your email address"``).
        subheadline: Smaller subtitle line rendered directly beneath the headline.
        body_html: Raw HTML snippet injected into the card body section. Callers
            are responsible for any escaping of user-supplied values interpolated
            into this string.
        cta_text: Label for the call-to-action button. Omit (or pass ``None``)
            to suppress the button entirely.
        cta_url: Destination URL for the call-to-action button and the plain-text
            fallback link. Omit (or pass ``None``) to suppress both.
        footer_note: Optional extra line appended inside the footer, e.g. an
            expiry warning or an "if you didn't request this" notice.

    Returns:
        A complete ``<!DOCTYPE html>`` string ready to be passed as the ``html``
        body of an outgoing email.
    """
    cta_block = ""
    if cta_text and cta_url:
        cta_block = f"""
        <tr>
          <td style="padding:0 40px 32px;">
            <table cellpadding="0" cellspacing="0"><tr><td>
              <a href="{cta_url}"
                 style="display:inline-block;padding:14px 36px;
                        background:linear-gradient(135deg,#7c3aed,#8b5cf6);
                        color:#ffffff;font-size:15px;font-weight:600;
                        text-decoration:none;border-radius:8px;
                        box-shadow:0 4px 14px rgba(124,58,237,.35);">
                {cta_text}
              </a>
            </td></tr></table>
          </td>
        </tr>"""

    fallback_block = ""
    if cta_url:
        fallback_block = f"""
        <tr>
          <td style="padding:0 40px 24px;">
            <p style="margin:0;font-size:12px;color:#a1a1aa;line-height:1.6;">
              Button not working? Copy this link into your browser:<br/>
              <a href="{cta_url}" style="color:#7c3aed;word-break:break-all;">{cta_url}</a>
            </p>
          </td>
        </tr>"""

    footer_extra = ""
    if footer_note:
        footer_extra = f'<p style="margin:6px 0 0;font-size:12px;color:#a1a1aa;">{footer_note}</p>'

    return f"""\
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8"/>
  <meta name="viewport" content="width=device-width,initial-scale=1"/>
  <title>{headline}</title>
</head>
<body style="margin:0;padding:0;background:#f0f1f5;font-family:'Inter',Helvetica,Arial,sans-serif;">
  <table width="100%" cellpadding="0" cellspacing="0" style="background:#f0f1f5;padding:48px 0;">
    <tr><td align="center">
      <table width="520" cellpadding="0" cellspacing="0"
             style="max-width:520px;width:100%;background:#ffffff;
                    border-radius:16px;overflow:hidden;
                    box-shadow:0 4px 24px rgba(0,0,0,.08);">

        <!-- ── Header ── -->
        <tr>
          <td style="background:linear-gradient(135deg,#5b21b6 0%,#7c3aed 50%,#8b5cf6 100%);
                     padding:36px 40px 32px;">
            <table width="100%" cellpadding="0" cellspacing="0">
              <tr>
                <td>
                  <p style="margin:0;font-size:11px;font-weight:700;letter-spacing:.14em;
                             text-transform:uppercase;color:rgba(255,255,255,.6);">
                    READY2REVIEW
                  </p>
                  <h1 style="margin:6px 0 0;font-size:26px;font-weight:800;
                              color:#ffffff;letter-spacing:-.5px;line-height:1.2;">
                    R2R
                  </h1>
                  <p style="margin:4px 0 0;font-size:12px;color:rgba(255,255,255,.65);">
                    Review Automation Platform
                  </p>
                </td>
                <td align="right" valign="middle">
                  <div style="width:52px;height:52px;border-radius:14px;
                               background:rgba(255,255,255,.12);
                               display:flex;align-items:center;justify-content:center;
                               font-size:26px;line-height:52px;text-align:center;">
                    {icon}
                  </div>
                </td>
              </tr>
            </table>
          </td>
        </tr>

        <!-- ── Divider accent line ── -->
        <tr>
          <td style="height:3px;
                     background:linear-gradient(90deg,#7c3aed,#a78bfa,#c4b5fd);"></td>
        </tr>

        <!-- ── Headline ── -->
        <tr>
          <td style="padding:36px 40px 8px;">
            <h2 style="margin:0;font-size:22px;font-weight:700;
                        color:#18181b;letter-spacing:-.3px;">
              {headline}
            </h2>
            <p style="margin:8px 0 0;font-size:14px;color:#71717a;font-weight:500;">
              {subheadline}
            </p>
          </td>
        </tr>

        <!-- ── Body ── -->
        <tr>
          <td style="padding:20px 40px 28px;">
            {body_html}
          </td>
        </tr>

        <!-- ── CTA ── -->
        {cta_block}
        {fallback_block}

        <!-- ── Footer ── -->
        <tr>
          <td style="padding:20px 40px 28px;
                     border-top:1px solid #f4f4f5;">
            <p style="margin:0;font-size:12px;color:#a1a1aa;line-height:1.6;">
              You received this email because you have an account on
              <a href="https://ready2review.com" style="color:#7c3aed;text-decoration:none;">
                ready2review.com</a>.
              If this was unexpected, you can safely ignore it.
            </p>
            {footer_extra}
          </td>
        </tr>

      </table>

      <!-- ── Below-card note ── -->
      <p style="margin:24px 0 0;font-size:11px;color:#a1a1aa;text-align:center;">
        &copy; {datetime.now(UTC).year} R2R &mdash; Review Automation Platform
      </p>
    </td></tr>
  </table>
</body>
</html>"""


# ---------------------------------------------------------------------------
# Internal send helper
# ---------------------------------------------------------------------------

def _send(*, to_email: str, subject: str, html: str) -> None:
    """Send a transactional email via the Resend API.

    This is the single low-level dispatch point for all outgoing mail. If
    ``RESEND_API_KEY`` is not configured the call is silently skipped with a
    warning log entry, allowing the application to run in environments where
    email delivery is not required (e.g. local development or CI).

    Any exception raised by the Resend client (network error, invalid address,
    API quota exceeded, etc.) is caught, logged at ERROR level, and swallowed so
    that a failed email never propagates an exception to the caller.

    Args:
        to_email: Recipient email address (single address; the Resend API
            receives it wrapped in a list internally).
        subject: Plain-text email subject line.
        html: Full HTML body of the email, typically produced by
            :func:`_base_html`.
    """
    if not settings.resend_api_key:
        log.warning("RESEND_API_KEY not set — skipping email to %s | subject: %s", to_email, subject)
        return
    resend.api_key = settings.resend_api_key
    try:
        resend.Emails.send({
            "from": settings.email_from,
            "to": [to_email],
            "subject": subject,
            "html": html,
        })
    except Exception as exc:
        log.error("Failed to send email to %s (%s): %s", to_email, subject, exc)


# ---------------------------------------------------------------------------
# ── AUTHENTICATION ──────────────────────────────────────────────────────────
# ---------------------------------------------------------------------------

def send_verification_email(to_email: str, name: str | None, token: str) -> None:
    """Send an email verification link to a newly registered user.

    Triggered immediately after registration. The email contains a CTA button
    linking to the frontend's ``/verify-email`` route with the token as a query
    parameter. The token expires after 24 hours; after that the user must
    request a new verification email.

    Args:
        to_email: Recipient email address (the address to be verified).
        name: Display name of the recipient used in the greeting. Falls back to
            ``"there"`` when ``None``.
        token: URL-safe verification token generated by
            :func:`generate_verification_token` and stored on the user record.
    """
    url = build_verification_url(token)
    display = name or "there"
    html = _base_html(
        icon="✉️",
        headline="Verify your email address",
        subheadline="One quick step before you get started",
        body_html=f"""
          <p style="margin:0 0 18px;font-size:15px;color:#3f3f46;line-height:1.7;">
            Hi <strong>{display}</strong>, welcome to R2R!<br/>
            Click the button below to confirm your email and activate your account.
          </p>
          <p style="margin:0;font-size:13px;color:#71717a;">
            This link expires in <strong>24 hours</strong>.
          </p>""",
        cta_text="Verify Email Address",
        cta_url=url,
        footer_note="Didn't create an account? You can safely ignore this email.",
    )
    _send(to_email=to_email, subject="Verify your email — R2R", html=html)


def send_welcome_email(to_email: str, name: str | None) -> None:
    """Send a welcome email after a user successfully verifies their email address.

    Triggered once the email-verification token has been accepted and the
    account is activated. The email gives a brief overview of R2R features
    (paper submission, reviewing, badges) and links the user directly to their
    dashboard.

    Args:
        to_email: Recipient email address.
        name: Display name of the recipient used in the heading and greeting.
            Falls back to ``"there"`` when ``None``.
    """
    display = name or "there"
    html = _base_html(
        icon="🎉",
        headline=f"Welcome to R2R, {display}!",
        subheadline="Your account is verified and ready to use",
        body_html="""
          <p style="margin:0 0 16px;font-size:15px;color:#3f3f46;line-height:1.7;">
            You're all set. Here's what you can do on R2R:
          </p>
          <table cellpadding="0" cellspacing="0" width="100%">
            <tr>
              <td style="padding:10px 0;border-bottom:1px solid #f4f4f5;">
                <span style="font-size:18px;">📄</span>
                <span style="font-size:14px;color:#3f3f46;margin-left:10px;font-weight:600;">
                  Submit papers</span>
                <span style="font-size:13px;color:#71717a;margin-left:6px;">
                  — upload your work for peer review</span>
              </td>
            </tr>
            <tr>
              <td style="padding:10px 0;border-bottom:1px solid #f4f4f5;">
                <span style="font-size:18px;">🔍</span>
                <span style="font-size:14px;color:#3f3f46;margin-left:10px;font-weight:600;">
                  Review papers</span>
                <span style="font-size:13px;color:#71717a;margin-left:6px;">
                  — accept assignments and submit reviews</span>
              </td>
            </tr>
            <tr>
              <td style="padding:10px 0;">
                <span style="font-size:18px;">🏆</span>
                <span style="font-size:14px;color:#3f3f46;margin-left:10px;font-weight:600;">
                  Earn badges</span>
                <span style="font-size:13px;color:#71717a;margin-left:6px;">
                  — get recognized for quality reviews</span>
              </td>
            </tr>
          </table>""",
        cta_text="Go to Dashboard",
        cta_url=settings.frontend_base_url,
    )
    _send(to_email=to_email, subject="Welcome to R2R — you're all set!", html=html)


def send_forgot_password_email(to_email: str, name: str | None, token: str) -> None:
    """Send a password-reset link to a user who requested a password change.

    The email contains a CTA button linking to the frontend's
    ``/#/reset-password`` route with the token as a query parameter. The token
    is valid for 1 hour. An inline warning box advises the recipient to ignore
    the email if they did not initiate the request.

    Args:
        to_email: Recipient email address associated with the account.
        name: Display name of the recipient used in the greeting. Falls back to
            ``"there"`` when ``None``.
        token: URL-safe password-reset token generated during the forgot-password
            flow and stored on the user record with an expiry timestamp.
    """
    url = build_reset_url(token)
    display = name or "there"
    html = _base_html(
        icon="🔐",
        headline="Reset your password",
        subheadline="We received a request to reset your R2R password",
        body_html=f"""
          <p style="margin:0 0 18px;font-size:15px;color:#3f3f46;line-height:1.7;">
            Hi <strong>{display}</strong>,<br/>
            Click the button below to choose a new password.
            This link is valid for <strong>1 hour</strong>.
          </p>
          <div style="background:#fef3c7;border:1px solid #fde68a;border-radius:8px;
                      padding:12px 16px;margin-bottom:4px;">
            <p style="margin:0;font-size:13px;color:#92400e;">
              ⚠️ If you didn't request this, your account is safe — just ignore this email.
            </p>
          </div>""",
        cta_text="Reset Password",
        cta_url=url,
        footer_note="This link expires in 1 hour for your security.",
    )
    _send(to_email=to_email, subject="Reset your R2R password", html=html)


def send_password_changed_email(to_email: str, name: str | None) -> None:
    """Send a security notification confirming a successful password change.

    Sent immediately after a password-reset (or in-profile password update) is
    applied. The email includes a warning directing the user to contact support
    if they did not initiate the change, providing an early indicator of
    unauthorized account access.

    Args:
        to_email: Recipient email address for the account whose password changed.
        name: Display name of the recipient used in the greeting. Falls back to
            ``"there"`` when ``None``.
    """
    display = name or "there"
    html = _base_html(
        icon="🔒",
        headline="Your password was changed",
        subheadline="This is a security confirmation from R2R",
        body_html=f"""
          <p style="margin:0 0 18px;font-size:15px;color:#3f3f46;line-height:1.7;">
            Hi <strong>{display}</strong>,<br/>
            Your R2R account password was successfully updated.
          </p>
          <div style="background:#fef3c7;border:1px solid #fde68a;border-radius:8px;
                      padding:12px 16px;">
            <p style="margin:0;font-size:13px;color:#92400e;">
              ⚠️ If you didn't make this change, please contact support immediately at
              <a href="mailto:support@ready2review.com" style="color:#92400e;">
                support@ready2review.com</a>.
            </p>
          </div>""",
        cta_text="Go to R2R",
        cta_url=settings.frontend_base_url,
    )
    _send(to_email=to_email, subject="Your R2R password has been changed", html=html)


# ---------------------------------------------------------------------------
# ── SUBMISSION ──────────────────────────────────────────────────────────────
# ---------------------------------------------------------------------------

def send_submission_received_email(to_email: str, name: str | None, paper_title: str) -> None:
    """Send a confirmation email to an author when their paper enters the review pipeline.

    Triggered when a paper transitions out of ``draft`` status (i.e. is formally
    submitted). The email reassures the author that their submission was received
    and that the lab coordinator will review it shortly.

    Args:
        to_email: Recipient email address (the paper's submitting author).
        name: Display name of the recipient used in the greeting. Falls back to
            ``"there"`` when ``None``.
        paper_title: Title of the submitted paper, displayed in a highlighted
            card inside the email body.
    """
    display = name or "there"
    html = _base_html(
        icon="📄",
        headline="Submission received",
        subheadline="Your paper is now in the review pipeline",
        body_html=f"""
          <p style="margin:0 0 16px;font-size:15px;color:#3f3f46;line-height:1.7;">
            Hi <strong>{display}</strong>,<br/>
            We've received your submission. The lab coordinator will review it shortly.
          </p>
          <div style="background:#f5f3ff;border:1px solid #ede9fe;
                      border-radius:10px;padding:16px 20px;margin-bottom:4px;">
            <p style="margin:0 0 4px;font-size:11px;font-weight:700;
                       letter-spacing:.1em;text-transform:uppercase;color:#7c3aed;">
              Submitted Paper
            </p>
            <p style="margin:0;font-size:15px;font-weight:600;color:#18181b;">
              {paper_title}
            </p>
          </div>""",
        cta_text="View Submission",
        cta_url=settings.frontend_base_url,
    )
    _send(to_email=to_email, subject=f"Submission received — {paper_title}", html=html)


# ---------------------------------------------------------------------------
# ── REVIEW ──────────────────────────────────────────────────────────────────
# ---------------------------------------------------------------------------

def send_reviewer_assigned_email(
    to_email: str, name: str | None, paper_title: str, deadline: str
) -> None:
    """Send an assignment notification email to a reviewer.

    Triggered when a lab director assigns a paper to a reviewer. The email
    displays the paper title and review deadline, and prompts the reviewer to
    accept or decline the assignment from their dashboard.

    Args:
        to_email: Recipient email address of the assigned reviewer.
        name: Display name of the reviewer used in the greeting. Falls back to
            ``"there"`` when ``None``.
        paper_title: Title of the paper the reviewer has been assigned to.
        deadline: Human-readable review deadline string (e.g. ``"May 10, 2025"``),
            displayed prominently in the email body.
    """
    display = name or "there"
    html = _base_html(
        icon="🔍",
        headline="You've been assigned a paper to review",
        subheadline="A new review assignment is waiting for your response",
        body_html=f"""
          <p style="margin:0 0 16px;font-size:15px;color:#3f3f46;line-height:1.7;">
            Hi <strong>{display}</strong>,<br/>
            The lab coordinator has assigned you a paper to review.
            Please accept or decline the assignment from your dashboard.
          </p>
          <div style="background:#f5f3ff;border:1px solid #ede9fe;
                      border-radius:10px;padding:16px 20px;margin-bottom:16px;">
            <p style="margin:0 0 4px;font-size:11px;font-weight:700;
                       letter-spacing:.1em;text-transform:uppercase;color:#7c3aed;">
              Paper
            </p>
            <p style="margin:0 0 12px;font-size:15px;font-weight:600;color:#18181b;">
              {paper_title}
            </p>
            <p style="margin:0 0 4px;font-size:11px;font-weight:700;
                       letter-spacing:.1em;text-transform:uppercase;color:#7c3aed;">
              Review Deadline
            </p>
            <p style="margin:0;font-size:14px;font-weight:600;color:#18181b;">
              {deadline}
            </p>
          </div>""",
        cta_text="View Assignment",
        cta_url=settings.frontend_base_url,
    )
    _send(to_email=to_email, subject=f"New review assignment — {paper_title}", html=html)


def send_review_reminder_email(
    to_email: str, name: str | None, paper_title: str, deadline: str
) -> None:
    """Send a deadline-approaching reminder email to a reviewer.

    Sent proactively (e.g. 48 hours before the review deadline) to remind a
    reviewer that their submission is due soon. Uses a warm-orange colour scheme
    to visually differentiate it from regular assignment notifications.

    Args:
        to_email: Recipient email address of the reviewer.
        name: Display name of the reviewer used in the greeting. Falls back to
            ``"there"`` when ``None``.
        paper_title: Title of the paper whose review is due.
        deadline: Human-readable deadline string displayed in the email body
            (e.g. ``"May 10, 2025"``).
    """
    display = name or "there"
    html = _base_html(
        icon="⏰",
        headline="Review deadline approaching",
        subheadline="Don't forget — your review is due soon",
        body_html=f"""
          <p style="margin:0 0 16px;font-size:15px;color:#3f3f46;line-height:1.7;">
            Hi <strong>{display}</strong>,<br/>
            This is a friendly reminder that your review deadline is coming up.
          </p>
          <div style="background:#fff7ed;border:1px solid #fed7aa;
                      border-radius:10px;padding:16px 20px;">
            <p style="margin:0 0 4px;font-size:11px;font-weight:700;
                       letter-spacing:.1em;text-transform:uppercase;color:#ea580c;">
              Paper
            </p>
            <p style="margin:0 0 12px;font-size:15px;font-weight:600;color:#18181b;">
              {paper_title}
            </p>
            <p style="margin:0 0 4px;font-size:11px;font-weight:700;
                       letter-spacing:.1em;text-transform:uppercase;color:#ea580c;">
              Deadline
            </p>
            <p style="margin:0;font-size:14px;font-weight:700;color:#ea580c;">
              {deadline}
            </p>
          </div>""",
        cta_text="Submit Review Now",
        cta_url=settings.frontend_base_url,
    )
    _send(to_email=to_email, subject=f"Reminder: review due for — {paper_title}", html=html)


def send_review_submitted_email(
    to_email: str, name: str | None, paper_title: str, recommendation: str
) -> None:
    """Send a notification email to an author when a reviewer submits their review.

    Triggered when a reviewer marks their review as complete. The email displays
    the reviewer's recommendation as a colour-coded badge: green for
    ``"accept"``, red for ``"reject"``, and amber for ``"revision"``. Any
    unrecognised recommendation value is title-cased and rendered in the default
    purple brand colour.

    Args:
        to_email: Recipient email address (the paper's author or authors).
        name: Display name of the recipient used in the greeting. Falls back to
            ``"there"`` when ``None``.
        paper_title: Title of the reviewed paper.
        recommendation: Reviewer's recommendation string. Expected values are
            ``"accept"``, ``"reject"``, or ``"revision"``; other values are
            displayed as-is after title-casing.
    """
    display = name or "there"
    rec_label = {"accept": "Accept", "reject": "Reject", "revision": "Minor Revision"}.get(
        recommendation, recommendation.title()
    )
    rec_color = {"accept": "#16a34a", "reject": "#dc2626", "revision": "#d97706"}.get(
        recommendation, "#7c3aed"
    )
    html = _base_html(
        icon="✅",
        headline="A review has been submitted",
        subheadline="One of your papers received a new review",
        body_html=f"""
          <p style="margin:0 0 16px;font-size:15px;color:#3f3f46;line-height:1.7;">
            Hi <strong>{display}</strong>,<br/>
            A reviewer has completed and submitted their review for your paper.
          </p>
          <div style="background:#f5f3ff;border:1px solid #ede9fe;
                      border-radius:10px;padding:16px 20px;">
            <p style="margin:0 0 4px;font-size:11px;font-weight:700;
                       letter-spacing:.1em;text-transform:uppercase;color:#7c3aed;">
              Paper
            </p>
            <p style="margin:0 0 12px;font-size:15px;font-weight:600;color:#18181b;">
              {paper_title}
            </p>
            <p style="margin:0 0 4px;font-size:11px;font-weight:700;
                       letter-spacing:.1em;text-transform:uppercase;color:#7c3aed;">
              Recommendation
            </p>
            <span style="display:inline-block;padding:4px 12px;border-radius:999px;
                         background:{rec_color}22;color:{rec_color};
                         font-size:13px;font-weight:700;">
              {rec_label}
            </span>
          </div>""",
        cta_text="View Review",
        cta_url=settings.frontend_base_url,
    )
    _send(to_email=to_email, subject=f"New review submitted for — {paper_title}", html=html)


# ---------------------------------------------------------------------------
# ── DECISION ────────────────────────────────────────────────────────────────
# ---------------------------------------------------------------------------

def send_revision_requested_email(to_email: str, name: str | None, paper_title: str) -> None:
    """Send an email to an author informing them that revisions have been requested.

    Triggered when the editorial decision for a paper is set to ``"revision"``
    (i.e. conditional acceptance pending changes). The email asks the author to
    review the reviewer feedback and submit an updated version of the paper.

    Args:
        to_email: Recipient email address (the paper's author).
        name: Display name of the recipient used in the greeting. Falls back to
            ``"there"`` when ``None``.
        paper_title: Title of the paper for which revisions are requested.
    """
    display = name or "there"
    html = _base_html(
        icon="✏️",
        headline="Revision requested for your paper",
        subheadline="The reviewers have requested changes before acceptance",
        body_html=f"""
          <p style="margin:0 0 16px;font-size:15px;color:#3f3f46;line-height:1.7;">
            Hi <strong>{display}</strong>,<br/>
            After careful review, the committee has requested revisions to your paper.
            Please review the feedback and submit an updated version.
          </p>
          <div style="background:#fffbeb;border:1px solid #fde68a;
                      border-radius:10px;padding:16px 20px;">
            <p style="margin:0 0 4px;font-size:11px;font-weight:700;
                       letter-spacing:.1em;text-transform:uppercase;color:#d97706;">
              Paper
            </p>
            <p style="margin:0;font-size:15px;font-weight:600;color:#18181b;">
              {paper_title}
            </p>
          </div>""",
        cta_text="View Feedback",
        cta_url=settings.frontend_base_url,
    )
    _send(to_email=to_email, subject=f"Revision requested — {paper_title}", html=html)


def send_paper_decision_email(
    to_email: str, name: str | None, paper_title: str, decision: str
) -> None:
    """Send the final acceptance or rejection decision email to a paper's author.

    Triggered when the lab director records an ``"accepted"`` or ``"rejected"``
    decision on a paper. The email's visual style adapts to the outcome: a green
    celebration card for acceptance and a neutral red card for rejection.
    Rejected-paper emails encourage the author to address reviewer feedback and
    resubmit.

    Args:
        to_email: Recipient email address (the paper's author).
        name: Display name of the recipient used in the greeting. Falls back to
            ``"there"`` when ``None``.
        paper_title: Title of the paper for which the decision was made.
        decision: Outcome string. Pass ``"accepted"`` to render the acceptance
            variant; any other value (e.g. ``"rejected"``) renders the rejection
            variant.
    """
    display = name or "there"
    accepted = decision == "accepted"
    icon = "🎉" if accepted else "📋"
    headline = "Congratulations — your paper was accepted!" if accepted else "Paper decision: not accepted"
    subheadline = (
        "Your work has been approved for publication"
        if accepted
        else "We appreciate your submission and effort"
    )
    color = "#16a34a" if accepted else "#dc2626"
    bg = "#f0fdf4" if accepted else "#fef2f2"
    border = "#bbf7d0" if accepted else "#fecaca"
    message = (
        "Your paper has been reviewed and <strong>accepted</strong>. "
        "The lab coordinator will reach out with next steps."
        if accepted
        else
        "After thorough review, your paper was <strong>not accepted</strong> in this round. "
        "We encourage you to address the reviewers' feedback and resubmit."
    )
    html = _base_html(
        icon=icon,
        headline=headline,
        subheadline=subheadline,
        body_html=f"""
          <p style="margin:0 0 16px;font-size:15px;color:#3f3f46;line-height:1.7;">
            Hi <strong>{display}</strong>,<br/>
            {message}
          </p>
          <div style="background:{bg};border:1px solid {border};
                      border-radius:10px;padding:16px 20px;">
            <p style="margin:0 0 4px;font-size:11px;font-weight:700;
                       letter-spacing:.1em;text-transform:uppercase;color:{color};">
              Paper
            </p>
            <p style="margin:0;font-size:15px;font-weight:600;color:#18181b;">
              {paper_title}
            </p>
          </div>""",
        cta_text="View Paper",
        cta_url=settings.frontend_base_url,
    )
    subject = (
        f"🎉 Accepted — {paper_title}" if accepted else f"Decision: not accepted — {paper_title}"
    )
    _send(to_email=to_email, subject=subject, html=html)


# ---------------------------------------------------------------------------
# ── DEADLINE ────────────────────────────────────────────────────────────────
# ---------------------------------------------------------------------------

def send_deadline_extended_email(
    to_email: str, name: str | None, paper_title: str, new_deadline: str
) -> None:
    """Send a confirmation email to a reviewer when their deadline extension is approved.

    Triggered when a lab director approves a reviewer's request for additional
    time. The email displays both the paper title and the newly approved
    deadline in a green success card so the reviewer has a clear record of the
    updated date.

    Args:
        to_email: Recipient email address of the reviewer whose extension was
            approved.
        name: Display name of the reviewer used in the greeting. Falls back to
            ``"there"`` when ``None``.
        paper_title: Title of the paper associated with the review assignment.
        new_deadline: Human-readable string representing the extended deadline
            (e.g. ``"May 20, 2025"``).
    """
    display = name or "there"
    html = _base_html(
        icon="📅",
        headline="Your deadline extension was approved",
        subheadline="You have more time to complete your review",
        body_html=f"""
          <p style="margin:0 0 16px;font-size:15px;color:#3f3f46;line-height:1.7;">
            Hi <strong>{display}</strong>,<br/>
            The lab coordinator has approved your extension request.
          </p>
          <div style="background:#f0fdf4;border:1px solid #bbf7d0;
                      border-radius:10px;padding:16px 20px;">
            <p style="margin:0 0 4px;font-size:11px;font-weight:700;
                       letter-spacing:.1em;text-transform:uppercase;color:#16a34a;">
              Paper
            </p>
            <p style="margin:0 0 12px;font-size:15px;font-weight:600;color:#18181b;">
              {paper_title}
            </p>
            <p style="margin:0 0 4px;font-size:11px;font-weight:700;
                       letter-spacing:.1em;text-transform:uppercase;color:#16a34a;">
              New Deadline
            </p>
            <p style="margin:0;font-size:16px;font-weight:700;color:#16a34a;">
              {new_deadline}
            </p>
          </div>""",
        cta_text="View Assignment",
        cta_url=settings.frontend_base_url,
    )
    _send(to_email=to_email, subject=f"Deadline extended — {paper_title}", html=html)


# ---------------------------------------------------------------------------
# ── LAB REQUEST ─────────────────────────────────────────────────────────────
# ---------------------------------------------------------------------------

def send_lab_request_notification(
    *,
    requester_name: str,
    requester_email: str,
    lab_name: str,
    university: str,
    department: str,
    research_area: str,
    notes: str | None,
) -> None:
    """Send an internal notification to the R2R support inbox for a new lab request.

    Triggered when a coordinator submits a request to create a new lab instance.
    The email is always addressed to ``ready2reviewsupport@gmail.com`` (not to
    the requester) and presents all request metadata in a structured table so
    the support team can review and act on it from the admin panel.

    All parameters are keyword-only to prevent positional argument confusion
    given the large number of fields.

    Args:
        requester_name: Full name of the coordinator who submitted the request.
        requester_email: Email address of the coordinator, shown below their name
            so the support team can reply directly.
        lab_name: Proposed name for the new lab.
        university: Name of the university or institution hosting the lab.
        department: Academic department within the institution.
        research_area: Primary research focus or keywords for the lab.
        notes: Optional free-text notes submitted by the requester. When
            provided, a dedicated "Notes" row is appended to the details table.
            Pass ``None`` to omit the row entirely.
    """
    notes_row = ""
    if notes:
        notes_row = f"""
            <tr>
              <td style="padding:10px 0;border-top:1px solid #f4f4f5;">
                <p style="margin:0 0 4px;font-size:11px;font-weight:700;
                           letter-spacing:.1em;text-transform:uppercase;color:#7c3aed;">Notes</p>
                <p style="margin:0;font-size:14px;color:#3f3f46;">{notes}</p>
              </td>
            </tr>"""

    html = _base_html(
        icon="🏛️",
        headline="New Lab Request Submitted",
        subheadline="A coordinator has requested a new lab instance on R2R",
        body_html=f"""
          <p style="margin:0 0 16px;font-size:15px;color:#3f3f46;line-height:1.7;">
            A new lab request is awaiting your review. Details below:
          </p>
          <div style="background:#f5f3ff;border:1px solid #ede9fe;border-radius:10px;padding:16px 20px;">
            <table cellpadding="0" cellspacing="0" width="100%">
              <tr>
                <td style="padding:10px 0;border-bottom:1px solid #f4f4f5;">
                  <p style="margin:0 0 4px;font-size:11px;font-weight:700;
                             letter-spacing:.1em;text-transform:uppercase;color:#7c3aed;">Coordinator</p>
                  <p style="margin:0;font-size:14px;font-weight:600;color:#18181b;">{requester_name}</p>
                  <p style="margin:2px 0 0;font-size:13px;color:#71717a;">{requester_email}</p>
                </td>
              </tr>
              <tr>
                <td style="padding:10px 0;border-bottom:1px solid #f4f4f5;">
                  <p style="margin:0 0 4px;font-size:11px;font-weight:700;
                             letter-spacing:.1em;text-transform:uppercase;color:#7c3aed;">Lab Name</p>
                  <p style="margin:0;font-size:14px;font-weight:600;color:#18181b;">{lab_name}</p>
                </td>
              </tr>
              <tr>
                <td style="padding:10px 0;border-bottom:1px solid #f4f4f5;">
                  <p style="margin:0 0 4px;font-size:11px;font-weight:700;
                             letter-spacing:.1em;text-transform:uppercase;color:#7c3aed;">Institution</p>
                  <p style="margin:0;font-size:14px;color:#3f3f46;">{university} — {department}</p>
                </td>
              </tr>
              <tr>
                <td style="padding:10px 0;border-bottom:1px solid #f4f4f5;">
                  <p style="margin:0 0 4px;font-size:11px;font-weight:700;
                             letter-spacing:.1em;text-transform:uppercase;color:#7c3aed;">Research Area</p>
                  <p style="margin:0;font-size:14px;color:#3f3f46;">{research_area}</p>
                </td>
              </tr>
              {notes_row}
            </table>
          </div>""",
        cta_text="Review in Admin Panel",
        cta_url=settings.frontend_base_url,
        footer_note="This notification was sent automatically when the lab request was submitted.",
    )
    _send(
        to_email="ready2reviewsupport@gmail.com",
        subject=f"[R2R] New lab request — {lab_name}",
        html=html,
    )


# ---------------------------------------------------------------------------
# ── SYSTEM ──────────────────────────────────────────────────────────────────
# ---------------------------------------------------------------------------

def send_role_assigned_email(to_email: str, name: str | None, lab_name: str) -> None:
    """Sent when a user joins a lab."""
    display = name or "there"
    html = _base_html(
        icon="🏛️",
        headline="You've joined a lab",
        subheadline="Your lab membership is now active",
        body_html=f"""
          <p style="margin:0 0 16px;font-size:15px;color:#3f3f46;line-height:1.7;">
            Hi <strong>{display}</strong>,<br/>
            You've successfully joined a lab on R2R. You can now submit papers,
            accept review assignments, and collaborate with your lab members.
          </p>
          <div style="background:#f5f3ff;border:1px solid #ede9fe;
                      border-radius:10px;padding:16px 20px;">
            <p style="margin:0 0 4px;font-size:11px;font-weight:700;
                       letter-spacing:.1em;text-transform:uppercase;color:#7c3aed;">
              Lab
            </p>
            <p style="margin:0;font-size:16px;font-weight:700;color:#18181b;">
              {lab_name}
            </p>
          </div>""",
        cta_text="Go to Dashboard",
        cta_url=settings.frontend_base_url,
    )
    _send(to_email=to_email, subject=f"You've joined {lab_name} on R2R", html=html)


def send_system_announcement_email(
    to_email: str, name: str | None, subject: str, message: str
) -> None:
    """Generic system announcement from admins."""
    display = name or "there"
    html = _base_html(
        icon="📢",
        headline=subject,
        subheadline="An announcement from the R2R team",
        body_html=f"""
          <p style="margin:0;font-size:15px;color:#3f3f46;line-height:1.7;">
            Hi <strong>{display}</strong>,<br/><br/>
            {message}
          </p>""",
        cta_text="Go to R2R",
        cta_url=settings.frontend_base_url,
    )
    _send(to_email=to_email, subject=subject, html=html)
