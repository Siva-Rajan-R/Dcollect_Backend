import html
import logging
from pathlib import Path
from typing import Optional, Tuple

from app.core.config import settings
from app.core.email_service import send_single_email

logger = logging.getLogger(__name__)

ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"
LOGO_PATH = ASSETS_DIR / "dcollect-logo.png"

SERVICE_LABELS = {
    "forms": "Forms & Records",
    "qrcodes": "QR Codes & Links",
    "cards": "Business Cards",
    "invoices": "Sales & Invoicing",
    "emails": "Email Automation",
    "tasks": "Task Tracker",
    "documents": "Documentation",
    "assets": "Asset Management",
    "settings": "Workspace Settings",
}

PERMISSION_BADGES = {
    "write": ("Read & Write", "#dcfce7", "#15803d", "#bbf7d0"),
    "read": ("Read Only", "#dbeafe", "#1d4ed8", "#bfdbfe"),
    "none": ("No Access", "#f1f5f9", "#64748b", "#e2e8f0"),
}


def _load_logo_bytes() -> Optional[bytes]:
    if LOGO_PATH.is_file():
        return LOGO_PATH.read_bytes()
    return None


def build_permissions_rows_html(service_permissions: dict) -> str:
    rows = []
    items = list(SERVICE_LABELS.items())
    for idx, (key, label) in enumerate(items):
        perm = (service_permissions or {}).get(key, "none")
        badge_text, bg_color, text_color, border_color = PERMISSION_BADGES.get(
            perm, PERMISSION_BADGES["none"]
        )
        border_bottom = "border-bottom:1px solid #e2e8f0;" if idx < len(items) - 1 else ""
        rows.append(
            f'<tr>'
            f'<td style="padding:10px 14px;{border_bottom}font-size:13px;font-weight:600;color:#0f172a;">{html.escape(label)}</td>'
            f'<td align="right" style="padding:10px 14px;{border_bottom}">'
            f'<span style="display:inline-block;padding:3px 10px;border-radius:999px;font-size:11px;font-weight:700;'
            f'background-color:{bg_color};color:{text_color};border:1px solid {border_color};">{badge_text}</span>'
            f'</td>'
            f'</tr>'
        )
    return "\n".join(rows)


def build_invitation_html(
    inviter_name: str,
    workspace_name: str,
    accept_url: str,
    service_permissions: dict,
    has_logo: bool,
) -> str:
    safe_inviter = html.escape(inviter_name)
    safe_workspace = html.escape(workspace_name)
    safe_url = html.escape(accept_url, quote=True)
    permissions_rows = build_permissions_rows_html(service_permissions)

    logo_block = (
        '<img src="cid:dcollect-logo" alt="DCollect" width="168" '
        'style="display:block;height:auto;max-width:168px;border:0;outline:none;text-decoration:none;" />'
        if has_logo
        else '<span style="font-size:22px;font-weight:800;letter-spacing:-0.02em;color:#0f172a;">DCollect</span>'
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Workspace Invitation — DCollect</title>
</head>
<body style="margin:0;padding:0;background-color:#f8fafc;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;color:#0f172a;">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background-color:#f8fafc;padding:36px 16px;">
    <tr>
      <td align="center">
        <table role="presentation" width="600" cellpadding="0" cellspacing="0" border="0" style="max-width:600px;width:100%;background-color:#ffffff;border:1px solid #e2e8f0;border-radius:16px;overflow:hidden;">
          <!-- Top Accent Bar -->
          <tr>
            <td style="height:4px;background:linear-gradient(90deg,#1d4ed8 0%,#2563eb 60%,#4f46e5 100%);font-size:0;line-height:0;">&nbsp;</td>
          </tr>

          <!-- Header with Attached Brand Logo -->
          <tr>
            <td style="padding:28px 32px 22px 32px;border-bottom:1px solid #f1f5f9;background-color:#ffffff;">
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
                <tr>
                  <td align="left" valign="middle">
                    {logo_block}
                  </td>
                  <td align="right" valign="middle">
                    <span style="display:inline-block;padding:5px 11px;border-radius:999px;background-color:#eff6ff;border:1px solid #bfdbfe;color:#1d4ed8;font-size:11px;font-weight:700;letter-spacing:0.04em;text-transform:uppercase;">
                      Workspace Invite
                    </span>
                  </td>
                </tr>
              </table>
            </td>
          </tr>

          <!-- Main Content -->
          <tr>
            <td style="padding:32px;">
              <h1 style="margin:0 0 12px 0;font-size:22px;line-height:1.3;font-weight:700;color:#0f172a;">
                You’ve been invited to collaborate on {safe_workspace}
              </h1>
              <p style="margin:0 0 22px 0;font-size:15px;line-height:1.6;color:#475569;">
                <strong style="color:#0f172a;">{safe_inviter}</strong> has shared access to the
                <strong style="color:#0f172a;">{safe_workspace}</strong> workspace with you on DCollect.
                Review your assigned module permissions below and accept to get started.
              </p>

              <!-- Workspace Summary Box -->
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:0 0 24px 0;background-color:#eff6ff;border:1px solid #bfdbfe;border-radius:12px;">
                <tr>
                  <td style="padding:16px 18px;">
                    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
                      <tr>
                        <td style="font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:0.06em;color:#1d4ed8;">
                          Workspace
                        </td>
                        <td align="right" style="font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:0.06em;color:#1d4ed8;">
                          Invited By
                        </td>
                      </tr>
                      <tr>
                        <td style="padding-top:4px;font-size:15px;font-weight:700;color:#0f172a;">
                          {safe_workspace}
                        </td>
                        <td align="right" style="padding-top:4px;font-size:14px;font-weight:600;color:#1e293b;">
                          {safe_inviter}
                        </td>
                      </tr>
                    </table>
                  </td>
                </tr>
              </table>

              <!-- Permissions Matrix -->
              <p style="margin:0 0 10px 0;font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:0.08em;color:#64748b;">
                Assigned Service Access
              </p>
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:0 0 28px 0;background-color:#f8fafc;border:1px solid #e2e8f0;border-radius:12px;overflow:hidden;">
                {permissions_rows}
              </table>

              <!-- Primary CTA Button -->
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
                <tr>
                  <td align="center" style="padding:4px 0 22px 0;">
                    <a href="{safe_url}" target="_blank" rel="noopener noreferrer"
                       style="display:inline-block;background-color:#1d4ed8;color:#ffffff;text-decoration:none;font-size:15px;font-weight:700;padding:14px 32px;border-radius:10px;box-shadow:0 4px 12px rgba(29,78,216,0.22);">
                      Accept Workspace Invitation
                    </a>
                  </td>
                </tr>
              </table>

              <!-- Fallback Link -->
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background-color:#f8fafc;border:1px solid #e2e8f0;border-radius:10px;">
                <tr>
                  <td style="padding:14px 16px;">
                    <p style="margin:0 0 6px 0;font-size:12px;font-weight:600;color:#475569;">
                      Or paste this invitation link into your browser:
                    </p>
                    <p style="margin:0;font-size:12px;line-height:1.5;word-break:break-all;color:#1d4ed8;">
                      <a href="{safe_url}" style="color:#1d4ed8;text-decoration:underline;">{safe_url}</a>
                    </p>
                  </td>
                </tr>
              </table>

              <p style="margin:20px 0 0 0;font-size:12px;line-height:1.5;color:#64748b;text-align:center;">
                This invitation expires in <strong style="color:#0f172a;">3 days</strong>.
                If it expires, ask the workspace owner to resend it.
              </p>
            </td>
          </tr>

          <!-- Footer -->
          <tr>
            <td style="padding:20px 32px;background-color:#f8fafc;border-top:1px solid #e2e8f0;text-align:center;">
              <p style="margin:0 0 6px 0;font-size:12px;color:#64748b;">
                If you weren’t expecting this invitation, you can safely ignore this email.
              </p>
              <p style="margin:0;font-size:11px;font-weight:600;color:#94a3b8;">
                DCollect &bull; Collect &bull; Automate &bull; Grow
              </p>
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""


async def send_invitation_email(
    to_email: str,
    inviter_name: str,
    workspace_name: str,
    accept_url: str,
    service_permissions: dict,
) -> Tuple[bool, Optional[str]]:
    """Send a workspace invitation through DCollect's server SMTP account."""
    if not (settings.SMTP_ENABLED and settings.SMTP_HOST and settings.SMTP_USER and settings.SMTP_PASSWORD):
        logger.warning("Workspace invitation email skipped because system SMTP is disabled or incomplete")
        return False, "DCollect invitation email is unavailable."

    password = settings.SMTP_PASSWORD
    if settings.SMTP_HOST.lower().rstrip(".") == "smtp.gmail.com":
        # Gmail displays app passwords in groups separated by spaces.
        password = "".join(password.split())

    config = {
        "provider": "smtp",
        "from_name": "DCollect",
        "from_email": settings.SMTP_FROM or settings.SMTP_USER,
        "smtp_host": settings.SMTP_HOST,
        "smtp_port": settings.SMTP_PORT,
        "smtp_user": settings.SMTP_USER,
        "smtp_password": password,
        "smtp_security": "ssl" if settings.SMTP_PORT == 465 else "tls",
    }

    logo_bytes = _load_logo_bytes()
    attachments = []
    if logo_bytes:
        attachments.append({
            "filename": "dcollect-logo.png",
            "content": logo_bytes,
            "content_type": "image/png",
            "inline": True,
            "content_id": "dcollect-logo",
        })

    html_body = build_invitation_html(
        inviter_name=inviter_name,
        workspace_name=workspace_name,
        accept_url=accept_url,
        service_permissions=service_permissions,
        has_logo=bool(logo_bytes),
    )

    subject = f"You're invited to {workspace_name} on DCollect"

    try:
        await send_single_email(
            config=config,
            to_email=to_email,
            subject=subject,
            body_content=html_body,
            body_type="html",
            attachments=attachments or None,
        )
        return True, None
    except Exception as exc:
        logger.warning("System SMTP could not deliver a workspace invitation (%s)", type(exc).__name__)
        return False, "DCollect’s mail server could not deliver the invitation."
