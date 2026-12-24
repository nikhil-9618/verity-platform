"""HTML and plain-text templates for account security email.

Templates never contain secrets other than the single action link the
recipient needs. They include branding, purpose, expiry and a clear
"you did not request this" instruction.
"""
from __future__ import annotations

from dataclasses import dataclass
from html import escape

from app.core.config import settings

BRAND = "Deepfake Verification Platform"
FOOTER = (
    "This message was sent by the Deepfake Verification Platform. "
    "Audio and video findings are separate and are not proof of identity."
)


@dataclass(frozen=True)
class RenderedEmail:
    subject: str
    html: str
    text: str


def _layout(title: str, intro: str, action_label: str, link: str, expiry: str, warning: str) -> str:
    safe_title = escape(title)
    safe_intro = escape(intro)
    safe_label = escape(action_label)
    safe_link = escape(link, quote=True)
    safe_expiry = escape(expiry)
    safe_warning = escape(warning)
    return f"""<!doctype html>
<html lang="en">
  <body style="margin:0;padding:0;background:#0b1220;font-family:Arial,Helvetica,sans-serif;color:#e2e8f0;">
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#0b1220;padding:24px 12px;">
      <tr>
        <td align="center">
          <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:520px;background:#111a2e;border:1px solid #1f2a44;border-radius:10px;">
            <tr>
              <td style="padding:20px 24px;border-bottom:1px solid #1f2a44;">
                <span style="font-size:14px;font-weight:bold;color:#67e8f9;">{escape(BRAND)}</span>
              </td>
            </tr>
            <tr>
              <td style="padding:24px;">
                <h1 style="margin:0 0 12px;font-size:18px;color:#ffffff;">{safe_title}</h1>
                <p style="margin:0 0 18px;font-size:14px;line-height:1.6;color:#cbd5e1;">{safe_intro}</p>
                <p style="margin:0 0 20px;">
                  <a href="{safe_link}" style="display:inline-block;background:#22d3ee;color:#06202b;font-size:14px;font-weight:bold;padding:11px 18px;border-radius:6px;text-decoration:none;">{safe_label}</a>
                </p>
                <p style="margin:0 0 8px;font-size:12px;color:#94a3b8;">This link expires {safe_expiry} and can be used one time.</p>
                <p style="margin:0 0 16px;font-size:12px;color:#94a3b8;word-break:break-all;">If the button does not work, copy this address into your browser:<br />{safe_link}</p>
                <p style="margin:0;padding:12px;background:#0b1220;border-radius:6px;font-size:12px;line-height:1.6;color:#fca5a5;">{safe_warning}</p>
              </td>
            </tr>
            <tr>
              <td style="padding:16px 24px;border-top:1px solid #1f2a44;font-size:11px;line-height:1.6;color:#64748b;">{escape(FOOTER)}</td>
            </tr>
          </table>
        </td>
      </tr>
    </table>
  </body>
</html>"""


def verification_email(full_name: str, token: str, ttl_minutes: int) -> RenderedEmail:
    link = f"{settings.frontend_base_url}/verify-email?token={token}"
    name = (full_name or "").strip() or "there"
    hours = max(1, round(ttl_minutes / 60))
    expiry = f"in {hours} hour{'s' if hours != 1 else ''}"
    subject = f"Verify your email address - {BRAND}"
    text = (
        f"Hello {name},\n\n"
        "Confirm that this email address belongs to you. Use this link to verify it:\n\n"
        f"{link}\n\n"
        f"The link expires {expiry} and works one time.\n\n"
        "If you did not create an account, ignore this message. No account access is possible until the address is verified.\n\n"
        f"{FOOTER}\n"
    )
    html = _layout(
        "Verify your email address",
        f"Hello {name}, confirm that this email address belongs to you. After verification you can sign in and use the workspace.",
        "Verify email address",
        link,
        expiry,
        "If you did not create an account, ignore this message. The account stays locked until the address is verified.",
    )
    return RenderedEmail(subject=subject, html=html, text=text)


def password_reset_email(full_name: str, token: str, ttl_minutes: int) -> RenderedEmail:
    link = f"{settings.frontend_base_url}/reset-password?token={token}"
    name = (full_name or "").strip() or "there"
    expiry = f"in {ttl_minutes} minutes"
    subject = f"Reset your password - {BRAND}"
    text = (
        f"Hello {name},\n\n"
        "A password reset was requested for your account. Use this link to choose a new password:\n\n"
        f"{link}\n\n"
        f"The link expires {expiry} and works one time. All existing sessions are signed out when the password changes.\n\n"
        "If you did not request a reset, ignore this message. Your password stays the same.\n\n"
        f"{FOOTER}\n"
    )
    html = _layout(
        "Reset your password",
        f"Hello {name}, a password reset was requested for your account. Choose a new password with the button below.",
        "Choose a new password",
        link,
        expiry,
        "If you did not request a reset, ignore this message. Your password does not change.",
    )
    return RenderedEmail(subject=subject, html=html, text=text)


def challenge_email(claimed_identity: str, code: str, ttl_minutes: int, session_ref: str) -> RenderedEmail:
    safe_identity = escape(claimed_identity or "a contact")
    expiry = f"in {ttl_minutes} minutes"
    subject = f"Verification challenge {session_ref} - {BRAND}"
    text = (
        "A request claims to come from you.\n\n"
        f"Someone opened communication verification session {session_ref} and claims to be {claimed_identity or 'you'}.\n\n"
        f"Challenge code: {code}\n\n"
        f"This code expires {expiry} and works one time.\n\n"
        "Return this code to the person who contacted you, using the channel you already trust. "
        "If you did not expect this request, do not share the code and report the contact.\n\n"
        "Returning the code only proves access to this mailbox. It is not proof of identity by itself.\n\n"
        f"{FOOTER}\n"
    )
    html = f"""<!doctype html>
<html lang="en">
  <body style="margin:0;padding:0;background:#0b1220;font-family:Arial,Helvetica,sans-serif;color:#e2e8f0;">
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#0b1220;padding:24px 12px;">
      <tr><td align="center">
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:520px;background:#111a2e;border:1px solid #1f2a44;border-radius:10px;">
          <tr><td style="padding:20px 24px;border-bottom:1px solid #1f2a44;"><span style="font-size:14px;font-weight:bold;color:#67e8f9;">{escape(BRAND)}</span></td></tr>
          <tr><td style="padding:24px;">
            <h1 style="margin:0 0 12px;font-size:18px;color:#ffffff;">Verification challenge</h1>
            <p style="margin:0 0 16px;font-size:14px;line-height:1.6;color:#cbd5e1;">Someone opened communication verification session <strong>{escape(session_ref)}</strong> and claims to be <strong>{safe_identity}</strong>.</p>
            <p style="margin:0 0 16px;font-family:monospace;font-size:26px;letter-spacing:3px;color:#ffffff;background:#0b1220;border:1px solid #1f2a44;border-radius:8px;padding:16px;text-align:center;">{escape(code)}</p>
            <p style="margin:0 0 16px;font-size:12px;color:#94a3b8;">This code expires {escape(expiry)} and works one time.</p>
            <p style="margin:0;padding:12px;background:#0b1220;border-radius:6px;font-size:12px;line-height:1.6;color:#fca5a5;">If you did not expect this request, do not share the code and report the contact. Returning the code only proves access to this mailbox, not identity.</p>
          </td></tr>
          <tr><td style="padding:16px 24px;border-top:1px solid #1f2a44;font-size:11px;line-height:1.6;color:#64748b;">{escape(FOOTER)}</td></tr>
        </table>
      </td></tr>
    </table>
  </body>
</html>"""
    return RenderedEmail(subject=subject, html=html, text=text)
