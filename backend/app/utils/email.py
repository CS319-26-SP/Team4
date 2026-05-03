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
    return secrets.token_urlsafe(32)


def build_verification_url(token: str) -> str:
    return f"{settings.frontend_base_url}/verify-email?token={token}"


def build_reset_url(token: str) -> str:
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
    """Email verification — sent on register."""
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
    """Welcome — sent after successful email verification."""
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
    """Password reset link — expires in 1 hour."""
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
    """Security notification — sent after password is successfully changed."""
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
    """Sent to author when paper first moves out of draft."""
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
    """Sent to reviewer when assigned to a paper."""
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
    """Sent to reviewer when deadline is approaching."""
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
    """Sent to paper author when a review is submitted for their paper."""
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
    """Sent to author when revision is requested."""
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
    """Sent to author when paper is accepted or rejected."""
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
    """Sent to reviewer when their extension request is approved."""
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
    """Notify the support inbox when a new lab request is submitted."""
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
