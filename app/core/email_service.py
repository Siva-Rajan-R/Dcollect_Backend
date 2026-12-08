import logging
import re
from typing import Dict, Any, List, Optional
import aiosmtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.application import MIMEApplication
from email.mime.image import MIMEImage
import httpx

logger = logging.getLogger(__name__)

async def send_single_email(
    config: Dict[str, Any],
    to_email: str,
    subject: str,
    body_content: str,
    body_type: str = "html",
    attachments: Optional[List[Dict[str, Any]]] = None,
) -> bool:
    """
    Sends an email using the specified email configuration.
    Supports SMTP (with TLS/SSL/none) and API providers (Resend, SendGrid).
    attachments: list of dicts with {"filename": str, "content": str/bytes, "content_type": str}
    """
    provider = config.get("provider", "smtp").lower()
    from_name = config.get("from_name", "DCollect")
    from_email = config.get("from_email")
    reply_to = config.get("reply_to")

    if not from_email:
        raise ValueError("Missing 'from_email' in email configuration.")

    from_header = f"{from_name} <{from_email}>" if from_name else from_email

    # --- SMTP Delivery (Custom SMTP, Gmail, Outlook, Zoho, Yahoo, Amazon SES) ---
    if provider in ("smtp", "gmail", "outlook", "zoho", "yahoo", "ses"):
        host = config.get("smtp_host", "smtp.gmail.com")
        port = int(config.get("smtp_port", 587))
        user = config.get("smtp_user")
        password = config.get("smtp_password")
        security = config.get("smtp_security", "tls").lower()

        inline_attachments = [att for att in (attachments or []) if att.get("inline")]
        regular_attachments = [att for att in (attachments or []) if not att.get("inline")]

        msg = MIMEMultipart("mixed")
        msg["Subject"] = subject
        msg["From"] = from_header
        msg["To"] = to_email
        if reply_to:
            msg["Reply-To"] = reply_to

        # Body part (wrapped in multipart/related when inline CID images are present)
        alt_part = MIMEMultipart("alternative")
        is_html = body_type == "html" or bool(re.search(r"<\/?[a-z][\s\S]*>", body_content, re.IGNORECASE))
        if is_html:
            plain_fallback = re.sub(r"<[^>]+>", "", body_content) or "Please view this email in an HTML-capable email client."
            alt_part.attach(MIMEText(plain_fallback, "plain", "utf-8"))
            alt_part.attach(MIMEText(body_content, "html", "utf-8"))
        else:
            html_version = f"<!DOCTYPE html><html><body style='font-family:-apple-system,BlinkMacSystemFont,\"Segoe UI\",Roboto,sans-serif;font-size:14px;line-height:1.6;color:#1e293b;padding:16px;'>{body_content.replace(chr(10), '<br/>')}</body></html>"
            alt_part.attach(MIMEText(body_content, "plain", "utf-8"))
            alt_part.attach(MIMEText(html_version, "html", "utf-8"))

        if inline_attachments:
            related_part = MIMEMultipart("related")
            related_part.attach(alt_part)
            for att in inline_attachments:
                fname = att.get("filename", "logo.png")
                raw_data = att.get("content", b"")
                content_type = att.get("content_type", "image/png")
                content_id = att.get("content_id", fname)
                if isinstance(raw_data, str):
                    raw_data = raw_data.encode("utf-8")
                if content_type.startswith("image/"):
                    img_subtype = content_type.split("/", 1)[1]
                    img_part = MIMEImage(raw_data, _subtype=img_subtype)
                else:
                    img_part = MIMEApplication(raw_data)
                img_part.add_header("Content-ID", f"<{content_id}>")
                img_part.add_header("Content-Disposition", "inline", filename=fname)
                related_part.attach(img_part)
            msg.attach(related_part)
        else:
            msg.attach(alt_part)

        # Regular file attachments
        if regular_attachments:
            for att in regular_attachments:
                fname = att.get("filename", "document.pdf")
                raw_data = att.get("content", b"")
                content_type = att.get("content_type", "application/pdf")
                if isinstance(raw_data, str):
                    raw_data = raw_data.encode("utf-8")
                
                subtype = "pdf" if fname.endswith(".pdf") or "pdf" in content_type else "octet-stream"
                part = MIMEApplication(raw_data, _subtype=subtype)
                part.add_header("Content-Disposition", "attachment", filename=fname)
                msg.attach(part)

        use_tls = security == "ssl" or port == 465
        start_tls = security == "tls" or port == 587

        await aiosmtplib.send(
            msg,
            hostname=host,
            port=port,
            username=user,
            password=password,
            use_tls=use_tls,
            start_tls=start_tls,
            timeout=25.0
        )
        return True

    # --- Resend API Delivery ---
    elif provider == "resend":
        api_key = config.get("api_key")
        if not api_key:
            raise ValueError("Missing Resend API Key in configuration.")
        
        payload: Dict[str, Any] = {
            "from": from_header,
            "to": [to_email],
            "subject": subject,
        }
        if reply_to:
            payload["reply_to"] = reply_to
        if body_type == "html":
            payload["html"] = body_content
        else:
            payload["text"] = body_content

        if attachments:
            import base64
            resend_att = []
            for att in attachments:
                raw_data = att.get("content", "")
                if isinstance(raw_data, str):
                    raw_data = raw_data.encode("utf-8")
                item: Dict[str, Any] = {
                    "filename": att.get("filename", "attachment.html"),
                    "content": base64.b64encode(raw_data).decode("ascii"),
                }
                if att.get("inline") and att.get("content_id"):
                    item["content_id"] = att["content_id"]
                resend_att.append(item)
            payload["attachments"] = resend_att

        async with httpx.AsyncClient(timeout=20.0) as client:
            res = await client.post(
                "https://api.resend.com/emails",
                headers={"Authorization": f"Bearer {api_key}"},
                json=payload
            )
            if res.status_code not in (200, 201):
                raise RuntimeError(f"Resend API error: {res.text}")
        return True

    # --- SendGrid API Delivery ---
    elif provider == "sendgrid":
        api_key = config.get("api_key")
        if not api_key:
            raise ValueError("Missing SendGrid API Key in configuration.")
        
        payload = {
            "personalizations": [{"to": [{"email": to_email}]}],
            "from": {"email": from_email, "name": from_name},
            "subject": subject,
            "content": [
                {
                    "type": "text/html" if body_type == "html" else "text/plain",
                    "value": body_content
                }
            ]
        }
        if reply_to:
            payload["reply_to"] = {"email": reply_to}

        if attachments:
            import base64
            sg_att = []
            for att in attachments:
                raw_data = att.get("content", "")
                if isinstance(raw_data, str):
                    raw_data = raw_data.encode("utf-8")
                sg_item: Dict[str, Any] = {
                    "content": base64.b64encode(raw_data).decode("ascii"),
                    "filename": att.get("filename", "attachment.html"),
                    "type": att.get("content_type", "text/html"),
                    "disposition": "inline" if att.get("inline") else "attachment",
                }
                if att.get("inline") and att.get("content_id"):
                    sg_item["content_id"] = att["content_id"]
                sg_att.append(sg_item)
            payload["attachments"] = sg_att

        async with httpx.AsyncClient(timeout=20.0) as client:
            res = await client.post(
                "https://api.sendgrid.com/v3/mail/send",
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json=payload
            )
            if res.status_code not in (200, 202):
                raise RuntimeError(f"SendGrid API error: {res.text}")
        return True

    # --- Mailgun API Delivery ---
    elif provider == "mailgun":
        api_key = config.get("api_key")
        domain = (config.get("domain") or "").strip()
        if not api_key or not domain:
            raise ValueError("Missing Mailgun API Key or Sending Domain in configuration.")

        form_data: Dict[str, Any] = {
            "from": from_header,
            "to": to_email,
            "subject": subject,
        }
        if body_type == "html":
            form_data["html"] = body_content
        else:
            form_data["text"] = body_content
        if reply_to:
            form_data["h:Reply-To"] = reply_to

        files = None
        if attachments:
            files = []
            for att in attachments:
                raw_data = att.get("content", b"")
                if isinstance(raw_data, str):
                    raw_data = raw_data.encode("utf-8")
                field_name = "inline" if att.get("inline") else "attachment"
                fname = att.get("content_id") if att.get("inline") and att.get("content_id") else att.get("filename", "attachment.pdf")
                files.append((field_name, (fname, raw_data, att.get("content_type", "application/pdf"))))

        async with httpx.AsyncClient(timeout=20.0) as client:
            res = await client.post(
                f"https://api.mailgun.net/v3/{domain}/messages",
                auth=("api", api_key),
                data=form_data,
                files=files,
            )
            if res.status_code not in (200, 201):
                raise RuntimeError(f"Mailgun API error: {res.text}")
        return True

    # --- Postmark API Delivery ---
    elif provider == "postmark":
        api_key = config.get("api_key")
        if not api_key:
            raise ValueError("Missing Postmark Server API Token in configuration.")

        payload = {
            "From": from_header,
            "To": to_email,
            "Subject": subject,
        }
        if body_type == "html":
            payload["HtmlBody"] = body_content
        else:
            payload["TextBody"] = body_content
        if reply_to:
            payload["ReplyTo"] = reply_to
        if attachments:
            import base64
            pm_att = []
            for att in attachments:
                raw_data = att.get("content", b"")
                if isinstance(raw_data, str):
                    raw_data = raw_data.encode("utf-8")
                pm_item: Dict[str, Any] = {
                    "Name": att.get("filename", "attachment.pdf"),
                    "Content": base64.b64encode(raw_data).decode("ascii"),
                    "ContentType": att.get("content_type", "application/pdf"),
                }
                if att.get("inline") and att.get("content_id"):
                    pm_item["ContentID"] = f"cid:{att['content_id']}"
                pm_att.append(pm_item)
            payload["Attachments"] = pm_att

        async with httpx.AsyncClient(timeout=20.0) as client:
            res = await client.post(
                "https://api.postmarkapp.com/email",
                headers={"X-Postmark-Server-Token": api_key, "Content-Type": "application/json", "Accept": "application/json"},
                json=payload,
            )
            if res.status_code != 200:
                raise RuntimeError(f"Postmark API error: {res.text}")
        return True

    # --- Brevo (Sendinblue) API Delivery ---
    elif provider == "brevo":
        api_key = config.get("api_key")
        if not api_key:
            raise ValueError("Missing Brevo API Key in configuration.")

        payload = {
            "sender": {"name": from_name, "email": from_email},
            "to": [{"email": to_email}],
            "subject": subject,
        }
        if body_type == "html":
            payload["htmlContent"] = body_content
        else:
            payload["textContent"] = body_content
        if reply_to:
            payload["replyTo"] = {"email": reply_to}
        if attachments:
            import base64
            br_att = []
            for att in attachments:
                raw_data = att.get("content", b"")
                if isinstance(raw_data, str):
                    raw_data = raw_data.encode("utf-8")
                br_att.append({
                    "name": att.get("filename", "attachment.pdf"),
                    "content": base64.b64encode(raw_data).decode("ascii"),
                })
            payload["attachment"] = br_att

        async with httpx.AsyncClient(timeout=20.0) as client:
            res = await client.post(
                "https://api.brevo.com/v3/smtp/email",
                headers={"api-key": api_key, "Content-Type": "application/json"},
                json=payload,
            )
            if res.status_code not in (200, 201, 202):
                raise RuntimeError(f"Brevo API error: {res.text}")
        return True

    # --- MailerSend API Delivery ---
    elif provider == "mailersend":
        api_key = config.get("api_key")
        if not api_key:
            raise ValueError("Missing MailerSend API Key in configuration.")

        payload = {
            "from": {"email": from_email, "name": from_name},
            "to": [{"email": to_email}],
            "subject": subject,
        }
        if body_type == "html":
            payload["html"] = body_content
        else:
            payload["text"] = body_content
        if reply_to:
            payload["reply_to"] = {"email": reply_to}
        if attachments:
            import base64
            ms_att = []
            for att in attachments:
                raw_data = att.get("content", b"")
                if isinstance(raw_data, str):
                    raw_data = raw_data.encode("utf-8")
                ms_att.append({
                    "filename": att.get("filename", "attachment.pdf"),
                    "content": base64.b64encode(raw_data).decode("ascii"),
                    "disposition": "attachment",
                })
            payload["attachments"] = ms_att

        async with httpx.AsyncClient(timeout=20.0) as client:
            res = await client.post(
                "https://api.mailersend.com/v1/email",
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json=payload,
            )
            if res.status_code not in (200, 201, 202):
                raise RuntimeError(f"MailerSend API error: {res.text}")
        return True

    else:
        raise ValueError(f"Unsupported email provider: {provider}")


def substitute_template_variables(text: str, recipient: Dict[str, Any], extra: Optional[Dict[str, Any]] = None) -> str:
    """
    Substitutes {{name}}, {{email}}, {{company}}, and custom fields in subject or body.
    """
    if not text:
        return ""
    
    mapping = {
        "{{name}}": recipient.get("name") or "",
        "{{email}}": recipient.get("email") or "",
        "{{company}}": recipient.get("company") or "",
    }
    
    if extra:
        for k, v in extra.items():
            mapping[f"{{{{{k}}}}}"] = str(v)
            
    custom_fields = recipient.get("custom_fields", {}) or {}
    for k, v in custom_fields.items():
        mapping[f"{{{{{k}}}}}"] = str(v)

    res = text
    for placeholder, val in mapping.items():
        res = res.replace(placeholder, val)
    return res
