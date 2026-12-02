from typing import Dict, Any
import io
import base64
from urllib.parse import quote, quote_plus

def render_invoice_html(invoice: Dict[str, Any]) -> str:
    """
    Renders clean, self-contained printable HTML for an invoice.
    Supports 12 distinct templates:
    1. modern: Modern Minimalist
    2. corporate: Classic Corporate (Full-width banner & 2-box dossier)
    3. creative: Creative Brand (Split Sidebar 35/65 layout)
    4. bold_duotone: Vibrant Duotone (Modern Studio with gradient header)
    5. metro_grid: Bento Grid (Tech Startup 4 bento tiles)
    6. clean_compact: Compact Biller (Trade & Commercial single-page dense)
    7. classic_banker: Classic Banker (Formal Legal with tear-off remittance advice)
    8. elegant: Luxury Studio / Serif (Centered atelier serif)
    9. executive: Executive Suite (Asymmetric command box & solid header)
    10. pos_receipt: Thermal Receipt / POS (Centered register ticket)
    11. tech_cyber: Developer / SaaS (Dark Terminal layout)
    12. minimal: Pure Minimalist (Swiss Hero typography)
    """
    template_id = invoice.get("template_id", "modern").lower()
    accent_color = invoice.get("accent_color", "#2563eb")
    currency = invoice.get("currency_symbol", "$")
    company = invoice.get("company_details", {}) or {}
    client = invoice.get("client_details", {}) or {}
    payment = invoice.get("payment_details", {}) or {}
    items = invoice.get("items", [])
    invoice_number = invoice.get("invoice_number", "INV-0001")
    issue_date = invoice.get("issue_date", "")
    due_date = invoice.get("due_date", "")
    subtotal = float(invoice.get("subtotal", 0.0))
    discount_total = float(invoice.get("discount_total", 0.0))
    tax_total = float(invoice.get("tax_total", 0.0))
    shipping = float(invoice.get("shipping", 0.0))
    grand_total = float(invoice.get("grand_total", 0.0))
    notes = invoice.get("notes", "")
    terms = invoice.get("terms", "")
    footer_text = invoice.get("footer_text")
    if footer_text is None:
        footer_text = "Thank you for your business!"
    status = invoice.get("status", "draft").upper()

    # Paid Badge: only displayed when paid; DRAFT is completely hidden as per design guidelines
    paid_badge_html = '<span style="display: inline-block; padding: 4px 12px; border-radius: 9999px; font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.5px; background: #ecfdf5; color: #047857; border: 1px solid #a7f3d0; margin-bottom: 8px;">PAID</span>' if status == "PAID" else ""

    # Logos
    company_logo = (company.get("logo_url") or "").strip()
    client_logo = (client.get("logo_url") or "").strip()

    company_logo_html = f'<img src="{company_logo}" alt="Company Logo" style="max-height: 48px; max-width: 170px; object-fit: contain; margin-bottom: 8px; display: block;" />' if company_logo else ''
    client_logo_html = f'<img src="{client_logo}" alt="Client Logo" style="max-height: 40px; max-width: 140px; object-fit: contain; margin-bottom: 6px; display: block;" />' if client_logo else ''

    # UPI QR Code Auto-Generation
    upi_id = (payment.get("upi_id") or "").strip()
    upi_qr_html = ""
    if upi_id:
        company_name = company.get("name", "Merchant")
        from urllib.parse import quote, quote_plus
        upi_uri = f"upi://pay?pa={quote(upi_id)}&pn={quote(company_name)}&am={grand_total:.2f}&tn={quote(f'Invoice {invoice_number}')}&cu=INR"
        try:
            import qrcode
            qr = qrcode.QRCode(
                version=1,
                error_correction=qrcode.constants.ERROR_CORRECT_M,
                box_size=10,
                border=1,
            )
            qr.add_data(upi_uri)
            qr.make(fit=True)
            qr_img = qr.make_image(fill_color="#000000", back_color="#ffffff")
            buf = io.BytesIO()
            qr_img.save(buf, format="PNG")
            qr_b64 = base64.b64encode(buf.getvalue()).decode()
            qr_src = f"data:image/png;base64,{qr_b64}"
        except Exception:
            qr_src = f"https://api.qrserver.com/v1/create-qr-code/?size=180x180&color=000000&bgcolor=ffffff&data={quote_plus(upi_uri)}"

        upi_qr_html = f"""
        <div style="background: #ffffff; border: 1px solid #e2e8f0; border-radius: 10px; padding: 10px 12px; text-align: center; width: 155px; box-shadow: 0 1px 3px 0 rgba(0,0,0,0.05); break-inside: avoid; page-break-inside: avoid;">
          <div style="font-size: 9px; font-weight: 800; text-transform: uppercase; letter-spacing: 0.5px; color: #0f172a; margin-bottom: 5px;">
            ⚡ Scan & Pay via UPI
          </div>
          <img src="{qr_src}" alt="UPI QR Code" style="width: 112px; height: 112px; display: block; margin: 0 auto; border-radius: 4px;" />
          <div style="font-size: 10px; font-weight: 700; color: #334155; margin-top: 6px; word-break: break-all; font-family: monospace;">
            {upi_id}
          </div>
          <div style="font-size: 10px; color: #0f172a; font-weight: 800; margin-top: 2px;">
            Amount: ₹{grand_total:,.2f}
          </div>
          <div style="font-size: 8px; color: #94a3b8; margin-top: 3px; font-weight: 500;">
            GPay &bull; PhonePe &bull; Paytm &bull; BHIM
          </div>
        </div>
        """

    payment_info_html = ""
    if payment.get("bank_name") or payment.get("account_number") or upi_id:
        payment_info_html = f"""
        <div style="background: #f8fafc; border-radius: 10px; border: 1px solid #e2e8f0; padding: 14px 16px; margin-top: 16px; display: flex; justify-content: space-between; align-items: center; gap: 16px; flex-wrap: wrap; break-inside: avoid; page-break-inside: avoid;">
          <div style="flex: 1; min-width: 220px;">
            <h4 style="margin: 0 0 6px; font-size: 11px; font-weight: 700; text-transform: uppercase; color: #64748b; letter-spacing: 0.5px;">Payment Details & Remittance</h4>
            <div style="font-size: 12px; color: #334155; line-height: 1.55;">
              {f'<div><strong>Bank:</strong> {payment.get("bank_name")}</div>' if payment.get("bank_name") else ''}
              {f'<div><strong>Account Name:</strong> {payment.get("account_name")}</div>' if payment.get("account_name") else ''}
              {f'<div><strong>Account Number:</strong> {payment.get("account_number")}</div>' if payment.get("account_number") else ''}
              {f'<div><strong>IFSC / Routing:</strong> {payment.get("routing_code")}</div>' if payment.get("routing_code") else ''}
              {f'<div><strong>UPI ID:</strong> <span style="font-family: monospace; background: #e2e8f0; padding: 1px 6px; border-radius: 4px; font-weight: 600; color: #0f172a;">{upi_id}</span></div>' if upi_id else ''}
              {f'<div style="margin-top: 3px;"><strong>Payment Link:</strong> <a href="{payment.get("payment_link")}" target="_blank" style="color: {accent_color}; font-weight: 600; text-decoration: underline;">{payment.get("payment_link")}</a></div>' if payment.get("payment_link") else ''}
            </div>
          </div>
          {f'<div style="flex-shrink: 0; margin-left: auto;">{upi_qr_html}</div>' if upi_qr_html else ''}
        </div>
        """

    notes_html = f"""
    <div style="margin-top: 14px; break-inside: avoid; page-break-inside: avoid;">
      <h4 style="margin: 0 0 4px; font-size: 11px; font-weight: 700; text-transform: uppercase; color: #64748b; letter-spacing: 0.5px;">Notes</h4>
      <p style="margin: 0; font-size: 12px; color: #475569; line-height: 1.45;">{notes}</p>
    </div>
    """ if notes else ""

    terms_html = f"""
    <div style="margin-top: 10px; break-inside: avoid; page-break-inside: avoid;">
      <h4 style="margin: 0 0 4px; font-size: 11px; font-weight: 700; text-transform: uppercase; color: #64748b; letter-spacing: 0.5px;">Terms & Conditions</h4>
      <p style="margin: 0; font-size: 11px; color: #64748b; line-height: 1.45;">{terms}</p>
    </div>
    """ if terms else ""

    footer_html = f"""
    <div style="margin-top: 18px; padding-top: 10px; border-top: 1px solid #e2e8f0; text-align: center; font-size: 11px; color: #94a3b8; break-inside: avoid; page-break-inside: avoid;">
      {footer_text}
    </div>
    """ if footer_text and str(footer_text).strip() else ""

    # Line Item Rows Generator
    def build_item_rows(is_alt=False, is_mono=False, show_index=False):
        rows = ""
        for idx, item in enumerate(items, 1):
            desc = item.get("description", "")
            qty = item.get("quantity", 1)
            price = item.get("unit_price", 0)
            tot = item.get("total", qty * price)
            bg = "#f8fafc" if (is_alt and idx % 2 == 0) else "#ffffff"
            index_col = f'<td style="padding: 12px 10px; border-bottom: 1px solid #e2e8f0; text-align: center; color: #94a3b8; font-size: 11px; font-weight: 700;">{idx:02d}</td>' if show_index else ''
            rows += f"""
            <tr style="background: {bg};">
              {index_col}
              <td style="padding: 12px 14px; border-bottom: 1px solid #e2e8f0; color: #1e293b; font-weight: 500; { 'font-family: monospace;' if is_mono else '' }">
                {desc}
              </td>
              <td style="padding: 12px 14px; border-bottom: 1px solid #e2e8f0; text-align: center; color: #475569;">
                {qty}
              </td>
              <td style="padding: 12px 14px; border-bottom: 1px solid #e2e8f0; text-align: right; color: #475569; { 'font-family: monospace;' if is_mono else '' }">
                {currency}{price:,.2f}
              </td>
              <td style="padding: 12px 14px; border-bottom: 1px solid #e2e8f0; text-align: right; font-weight: 700; color: #0f172a; { 'font-family: monospace;' if is_mono else '' }">
                {currency}{tot:,.2f}
              </td>
            </tr>
            """
        return rows

    # Totals HTML Block
    totals_html = f"""
    <div style="display: flex; justify-content: flex-end; margin-bottom: 24px;">
      <div style="width: 280px; font-size: 13px;">
        <div style="display: flex; justify-content: space-between; padding: 6px 0; color: #475569;">
          <span>Subtotal:</span>
          <span style="font-weight: 600; color: #1e293b;">{currency}{subtotal:,.2f}</span>
        </div>
        {f'<div style="display: flex; justify-content: space-between; padding: 6px 0; color: #15803d;"><span>Discount:</span><span style="font-weight: 600;">-{currency}{discount_total:,.2f}</span></div>' if discount_total > 0 else ''}
        {f'<div style="display: flex; justify-content: space-between; padding: 6px 0; color: #475569;"><span>Tax:</span><span style="font-weight: 600; color: #1e293b;">+{currency}{tax_total:,.2f}</span></div>' if tax_total > 0 else ''}
        {f'<div style="display: flex; justify-content: space-between; padding: 6px 0; color: #475569;"><span>Shipping:</span><span style="font-weight: 600; color: #1e293b;">+{currency}{shipping:,.2f}</span></div>' if shipping > 0 else ''}
        <div style="display: flex; justify-content: space-between; padding: 12px 0 6px; border-top: 2px solid #0f172a; margin-top: 6px; font-size: 16px; font-weight: 800; color: #0f172a;">
          <span>Total Due:</span>
          <span style="color: {accent_color};">{currency}{grand_total:,.2f}</span>
        </div>
      </div>
    </div>
    """

    # ==========================================
    # 1. CREATIVE BRAND - TRUE SPLIT SIDEBAR
    # ==========================================
    if template_id == "creative":
        item_rows = build_item_rows(is_alt=True)
        return f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <title>Invoice {invoice_number}</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #f8fafc; margin: 0; padding: 30px 15px; color: #0f172a; }}
    .invoice-wrapper {{ max-width: 860px; margin: 0 auto; background: #ffffff; border-radius: 16px; box-shadow: 0 10px 25px -5px rgba(0,0,0,0.08); overflow: hidden; display: flex; border: 1px solid #e2e8f0; }}
    .sidebar {{ width: 35%; background: {accent_color}; color: #ffffff; padding: 36px 28px; display: flex; flex-direction: column; justify-content: space-between; }}
    .main-canvas {{ width: 65%; padding: 36px 32px; background: #ffffff; }}
    table {{ width: 100%; border-collapse: collapse; }}
    @media print {{ body {{ padding: 0 !important; background: #fff !important; }} .invoice-wrapper {{ box-shadow: none !important; border: none !important; }} }}
  </style>
</head>
<body>
  <div class="invoice-wrapper">
    <div class="sidebar">
      <div>
        {f'<div style="background: #ffffff; padding: 8px 12px; border-radius: 8px; display: inline-block; margin-bottom: 16px;">{company_logo_html}</div>' if company_logo else ''}
        <h2 style="margin: 0; font-size: 22px; font-weight: 900; letter-spacing: -0.5px;">{company.get("name", "Company Name")}</h2>
        <div style="font-size: 12px; opacity: 0.9; margin-top: 8px; line-height: 1.5;">
          {f'<div>{company.get("address")}</div>' if company.get("address") else ''}
          {f'<div>{company.get("email")}</div>' if company.get("email") else ''}
          {f'<div>{company.get("phone")}</div>' if company.get("phone") else ''}
          {f'<div>Tax ID: {company.get("tax_id")}</div>' if company.get("tax_id") else ''}
        </div>

        <div style="background: rgba(0,0,0,0.2); border-radius: 10px; padding: 14px; margin-top: 24px; font-size: 12px; line-height: 1.6;">
          <div style="display: flex; justify-content: space-between;"><span>Invoice No:</span><strong>#{invoice_number}</strong></div>
          <div style="display: flex; justify-content: space-between;"><span>Issued:</span><strong>{issue_date}</strong></div>
          <div style="display: flex; justify-content: space-between;"><span>Due Date:</span><strong>{due_date}</strong></div>
          {f'<div style="margin-top: 8px;">{paid_badge_html}</div>' if paid_badge_html else ''}
        </div>

        {f'<div style="margin-top: 20px;">{upi_qr_html}</div>' if upi_qr_html else ''}
      </div>

      <div style="font-size: 11px; opacity: 0.8; margin-top: 30px;">
        {f'<div style="font-style: italic; margin-bottom: 8px;">"{notes}"</div>' if notes else ''}
        <div>Official Invoice &bull; Generated via DCollect</div>
      </div>
    </div>

    <div class="main-canvas">
      <div style="display: flex; justify-content: space-between; align-items: flex-start; padding-bottom: 24px; border-bottom: 1px solid #f1f5f9; margin-bottom: 24px;">
        <div>
          <span style="font-size: 10px; font-weight: 800; text-transform: uppercase; letter-spacing: 1px; color: #94a3b8; display: block; margin-bottom: 4px;">INVOICED TO</span>
          <h3 style="margin: 0; font-size: 20px; font-weight: 900; color: #0f172a;">{client.get("name", "Client Name")}</h3>
          {f'<div style="font-size: 13px; font-weight: 600; color: #334155; margin-top: 2px;">{client.get("company")}</div>' if client.get("company") else ''}
          <div style="font-size: 12px; color: #64748b; margin-top: 4px; line-height: 1.4;">
            {f'<div>{client.get("address")}</div>' if client.get("address") else ''}
            {f'<div>{client.get("email")} &bull; {client.get("phone")}</div>' if client.get("email") else ''}
          </div>
        </div>
        {client_logo_html}
      </div>

      <div style="border-radius: 8px; overflow: hidden; border: 1px solid #e2e8f0; margin-bottom: 24px;">
        <table>
          <thead>
            <tr style="background: #f8fafc; border-bottom: 1px solid #e2e8f0; color: #475569; font-size: 11px; text-transform: uppercase;">
              <th style="padding: 12px; text-align: left;">Description</th>
              <th style="padding: 12px; text-align: center; width: 50px;">Qty</th>
              <th style="padding: 12px; text-align: right; width: 90px;">Price</th>
              <th style="padding: 12px; text-align: right; width: 100px;">Total</th>
            </tr>
          </thead>
          <tbody>
            {item_rows}
          </tbody>
        </table>
      </div>

      <div style="background: {accent_color}10; border: 2px solid {accent_color}; border-radius: 12px; padding: 18px 24px; display: flex; justify-content: space-between; align-items: center; margin-bottom: 20px;">
        <div>
          <span style="font-size: 11px; font-weight: 800; text-transform: uppercase; color: #64748b; letter-spacing: 0.5px;">Net Amount Due</span>
          <div style="font-size: 11px; color: #94a3b8;">Includes applicable taxes & fees</div>
        </div>
        <div style="font-size: 26px; font-weight: 900; color: {accent_color};">
          {currency}{grand_total:,.2f}
        </div>
      </div>

      {totals_html}
      {terms_html}
      {footer_html}
    </div>
  </div>
</body>
</html>"""

    # ==========================================
    # 2. VIBRANT DUOTONE (MODERN STUDIO)
    # ==========================================
    elif template_id == "bold_duotone":
        item_rows = build_item_rows(is_alt=True, show_index=True)
        return f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <title>Invoice {invoice_number}</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #f8fafc; margin: 0; padding: 30px 15px; color: #0f172a; }}
    .invoice-box {{ max-width: 820px; margin: 0 auto; background: #ffffff; border-radius: 16px; box-shadow: 0 10px 25px -5px rgba(0,0,0,0.08); overflow: hidden; border: 1px solid #e2e8f0; }}
    table {{ width: 100%; border-collapse: collapse; }}
    @media print {{ body {{ padding: 0 !important; background: #fff !important; }} .invoice-box {{ box-shadow: none !important; border: none !important; }} }}
  </style>
</head>
<body>
  <div class="invoice-box">
    <!-- Vibrant Gradient Header -->
    <div style="background: linear-gradient(135deg, {accent_color} 0%, #0f172a 100%); color: #ffffff; padding: 36px 32px;">
      <div style="display: flex; justify-content: space-between; align-items: flex-start;">
        <div>
          {f'<div style="background: #ffffff; padding: 6px 12px; border-radius: 8px; display: inline-block; margin-bottom: 12px;">{company_logo_html}</div>' if company_logo else ''}
          <h1 style="margin: 0; font-size: 30px; font-weight: 900; letter-spacing: -0.5px;">INVOICE</h1>
          <div style="font-size: 14px; font-weight: 700; color: #f1f5f9; opacity: 0.95; margin-top: 4px;">#{invoice_number}</div>
          <div style="font-size: 12px; opacity: 0.8; margin-top: 6px;">Issued: {issue_date} &bull; Due: {due_date}</div>
        </div>
        <div style="text-align: right;">
          {paid_badge_html}
          <div style="font-size: 11px; text-transform: uppercase; letter-spacing: 1px; opacity: 0.8; margin-top: 4px;">Grand Total Due</div>
          <div style="font-size: 32px; font-weight: 900; color: #ffffff;">{currency}{grand_total:,.2f}</div>
        </div>
      </div>
    </div>

    <div style="padding: 32px;">
      <!-- Parties Row -->
      <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 24px; margin-bottom: 28px;">
        <div style="background: #f8fafc; border-radius: 10px; padding: 18px; border: 1px solid #e2e8f0;">
          <div style="font-size: 10px; font-weight: 800; text-transform: uppercase; color: {accent_color}; letter-spacing: 0.5px; margin-bottom: 6px;">ISSUED BY</div>
          <div style="font-size: 16px; font-weight: 800; color: #0f172a;">{company.get("name", "Company Name")}</div>
          <div style="font-size: 12px; color: #64748b; margin-top: 4px; line-height: 1.5;">
            {f'<div>{company.get("address")}</div>' if company.get("address") else ''}
            {f'<div>{company.get("email")} &bull; {company.get("phone")}</div>' if company.get("email") else ''}
            {f'<div>Tax ID: {company.get("tax_id")}</div>' if company.get("tax_id") else ''}
          </div>
        </div>

        <div style="background: #f8fafc; border-radius: 10px; padding: 18px; border: 1px solid #e2e8f0;">
          <div style="display: flex; justify-content: space-between; align-items: flex-start;">
            <div style="font-size: 10px; font-weight: 800; text-transform: uppercase; color: {accent_color}; letter-spacing: 0.5px; margin-bottom: 6px;">PREPARED FOR</div>
            {client_logo_html}
          </div>
          <div style="font-size: 16px; font-weight: 800; color: #0f172a;">{client.get("name", "Client Name")}</div>
          {f'<div style="font-size: 13px; font-weight: 600; color: #334155;">{client.get("company")}</div>' if client.get("company") else ''}
          <div style="font-size: 12px; color: #64748b; margin-top: 4px; line-height: 1.5;">
            {f'<div>{client.get("address")}</div>' if client.get("address") else ''}
            {f'<div>{client.get("email")} &bull; {client.get("phone")}</div>' if client.get("email") else ''}
          </div>
        </div>
      </div>

      <!-- Line Items with badges -->
      <div style="border-radius: 10px; overflow: hidden; border: 1px solid #e2e8f0; margin-bottom: 24px;">
        <table>
          <thead>
            <tr style="background: #0f172a; color: #ffffff; text-transform: uppercase; font-size: 11px;">
              <th style="padding: 12px 10px; text-align: center; width: 40px;">#</th>
              <th style="padding: 12px 14px; text-align: left;">Item Description</th>
              <th style="padding: 12px 14px; text-align: center; width: 60px;">Qty</th>
              <th style="padding: 12px 14px; text-align: right; width: 100px;">Price</th>
              <th style="padding: 12px 14px; text-align: right; width: 110px;">Total</th>
            </tr>
          </thead>
          <tbody>
            {item_rows}
          </tbody>
        </table>
      </div>

      {totals_html}
      {payment_info_html}
      {notes_html}
      {terms_html}
      {footer_html}
    </div>
  </div>
</body>
</html>"""

    # ==========================================
    # 3. BENTO GRID (TECH STARTUP 4-TILES)
    # ==========================================
    elif template_id == "metro_grid":
        item_rows = build_item_rows(is_alt=True)
        return f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <title>Invoice {invoice_number}</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #f1f5f9; margin: 0; padding: 30px 15px; color: #0f172a; }}
    .invoice-box {{ max-width: 840px; margin: 0 auto; background: #ffffff; border-radius: 16px; box-shadow: 0 4px 6px -1px rgba(0,0,0,0.05); padding: 32px; border: 1px solid #cbd5e1; }}
    table {{ width: 100%; border-collapse: collapse; }}
    @media print {{ body {{ padding: 0 !important; background: #fff !important; }} .invoice-box {{ box-shadow: none !important; border: none !important; }} }}
  </style>
</head>
<body>
  <div class="invoice-box">
    <!-- 4 Bento Tiles Header -->
    <div style="display: grid; grid-template-columns: repeat(4, 1fr); gap: 14px; margin-bottom: 24px;">
      <!-- Tile 1: Issuer -->
      <div style="background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 12px; padding: 14px;">
        <div style="font-size: 10px; font-weight: 800; color: #94a3b8; text-transform: uppercase;">01 &bull; ISSUER</div>
        {f'<div style="margin-top: 4px;">{company_logo_html}</div>' if company_logo else ''}
        <div style="font-size: 13px; font-weight: 800; color: #0f172a; margin-top: 4px;">{company.get("name", "Issuer")}</div>
        <div style="font-size: 11px; color: #64748b; margin-top: 2px;">{company.get("email")}</div>
      </div>

      <!-- Tile 2: Client -->
      <div style="background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 12px; padding: 14px;">
        <div style="font-size: 10px; font-weight: 800; color: #94a3b8; text-transform: uppercase;">02 &bull; CLIENT</div>
        {f'<div style="margin-top: 4px;">{client_logo_html}</div>' if client_logo else ''}
        <div style="font-size: 13px; font-weight: 800; color: #0f172a; margin-top: 4px;">{client.get("name", "Client")}</div>
        <div style="font-size: 11px; color: #64748b; margin-top: 2px;">{client.get("company")}</div>
      </div>

      <!-- Tile 3: Schedule -->
      <div style="background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 12px; padding: 14px;">
        <div style="font-size: 10px; font-weight: 800; color: #94a3b8; text-transform: uppercase;">03 &bull; INVOICE REF</div>
        <div style="font-size: 13px; font-weight: 800; color: #0f172a; margin-top: 4px;">#{invoice_number}</div>
        <div style="font-size: 11px; color: #64748b; margin-top: 2px;">Due: {due_date}</div>
        {paid_badge_html}
      </div>

      <!-- Tile 4: Total Bento Card -->
      <div style="background: {accent_color}; color: #ffffff; border-radius: 12px; padding: 14px; display: flex; flex-direction: column; justify-content: space-between;">
        <div style="font-size: 10px; font-weight: 800; opacity: 0.85; text-transform: uppercase;">04 &bull; AMOUNT DUE</div>
        <div style="font-size: 22px; font-weight: 900; line-height: 1.1;">{currency}{grand_total:,.2f}</div>
        <div style="font-size: 10px; opacity: 0.8;">Net settlement</div>
      </div>
    </div>

    <!-- Line Items Bento Canvas -->
    <div style="border: 1px solid #e2e8f0; border-radius: 12px; overflow: hidden; margin-bottom: 24px;">
      <table>
        <thead>
          <tr style="background: #f8fafc; border-bottom: 1px solid #e2e8f0; color: #475569; font-size: 11px; text-transform: uppercase;">
            <th style="padding: 12px 14px; text-align: left;">Deliverable / Service</th>
            <th style="padding: 12px 14px; text-align: center; width: 60px;">Qty</th>
            <th style="padding: 12px 14px; text-align: right; width: 100px;">Price</th>
            <th style="padding: 12px 14px; text-align: right; width: 110px;">Total</th>
          </tr>
        </thead>
        <tbody>
          {item_rows}
        </tbody>
      </table>
    </div>

    {totals_html}
    {payment_info_html}
    {notes_html}
    {terms_html}
    {footer_html}
  </div>
</body>
</html>"""

    # ==========================================
    # 4. COMPACT BILLER (TRADE & DENSE COMMERCIAL)
    # ==========================================
    elif template_id == "clean_compact":
        item_rows = build_item_rows(is_alt=True)
        return f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <title>Invoice {invoice_number}</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #ffffff; margin: 0; padding: 25px 15px; color: #0f172a; font-size: 12px; }}
    .invoice-box {{ max-width: 800px; margin: 0 auto; border: 1px solid #94a3b8; padding: 24px; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 12px; }}
    @media print {{ body {{ padding: 0 !important; }} }}
  </style>
</head>
<body>
  <div class="invoice-box">
    <!-- Compact Header -->
    <div style="display: flex; justify-content: space-between; align-items: flex-start; padding-bottom: 16px; border-bottom: 2px solid #0f172a; margin-bottom: 16px;">
      <div style="display: flex; gap: 14px; align-items: center;">
        {company_logo_html}
        <div>
          <h2 style="margin: 0; font-size: 18px; font-weight: 900; color: #0f172a;">{company.get("name", "Business")}</h2>
          <div style="color: #64748b; font-size: 11px; margin-top: 2px;">
            {company.get("address")} &bull; {company.get("phone")}
          </div>
        </div>
      </div>
      <div style="text-align: right;">
        {paid_badge_html}
        <h1 style="margin: 0; font-size: 20px; font-weight: 900; color: #0f172a;">INVOICE</h1>
        <div style="font-weight: 800; color: {accent_color}; font-size: 12px;">#{invoice_number}</div>
        <div style="color: #64748b; font-size: 11px; margin-top: 2px;">Date: {issue_date} &bull; Due: {due_date}</div>
      </div>
    </div>

    <!-- Client Bar -->
    <div style="display: flex; justify-content: space-between; align-items: flex-start; background: #f8fafc; border: 1px solid #e2e8f0; padding: 12px 14px; margin-bottom: 16px;">
      <div>
        <span style="font-size: 10px; font-weight: 800; text-transform: uppercase; color: #64748b;">BILLED TO:</span>
        <strong style="margin-left: 6px; color: #0f172a;">{client.get("name", "Client")}</strong>
        {f' &bull; <span>{client.get("company")}</span>' if client.get("company") else ''}
        <div style="color: #64748b; font-size: 11px; margin-top: 2px;">{client.get("address")} &bull; {client.get("email")}</div>
      </div>
      {client_logo_html}
    </div>

    <!-- Items Table -->
    <table style="margin-bottom: 16px;">
      <thead>
        <tr style="background: #0f172a; color: #ffffff; text-transform: uppercase; font-size: 11px;">
          <th style="padding: 8px 10px; text-align: left;">Item Description</th>
          <th style="padding: 8px 10px; text-align: center; width: 50px;">Qty</th>
          <th style="padding: 8px 10px; text-align: right; width: 90px;">Price</th>
          <th style="padding: 8px 10px; text-align: right; width: 100px;">Amount</th>
        </tr>
      </thead>
      <tbody>
        {item_rows}
      </tbody>
    </table>

    {totals_html}
    {payment_info_html}
    {notes_html}
    {terms_html}
    {footer_html}
  </div>
</body>
</html>"""

    # ==========================================
    # 5. CLASSIC BANKER (FORMAL LEGAL & REMITTANCE)
    # ==========================================
    elif template_id == "classic_banker":
        item_rows = build_item_rows()
        return f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <title>Statement {invoice_number}</title>
  <style>
    body {{ font-family: "Times New Roman", Times, Georgia, serif; background: #ffffff; margin: 0; padding: 35px 20px; color: #1c1917; }}
    .invoice-box {{ max-width: 820px; margin: 0 auto; border: 1px solid #78716c; padding: 36px; }}
    table {{ width: 100%; border-collapse: collapse; }}
    @media print {{ body {{ padding: 0 !important; }} }}
  </style>
</head>
<body>
  <div class="invoice-box">
    <!-- Formal Double Rule Header -->
    <div style="border-top: 4px solid #1c1917; border-bottom: 2px solid #1c1917; padding: 18px 0; text-align: center; margin-bottom: 24px;">
      <div style="font-size: 10px; letter-spacing: 3px; text-transform: uppercase; color: #78716c; font-weight: 700;">COMMERCIAL STATEMENT & REMITTANCE ADVICE</div>
      {f'<div style="margin: 6px auto;">{company_logo_html}</div>' if company_logo else ''}
      <h1 style="margin: 4px 0 0; font-size: 26px; font-weight: bold; text-transform: uppercase; letter-spacing: 2px;">{company.get("name", "Chartered Corporation")}</h1>
      <div style="font-size: 12px; color: #78716c; margin-top: 4px;">{company.get("address")} &bull; Tax ID: {company.get("tax_id")}</div>
    </div>

    <!-- Formal Dossier Details -->
    <div style="display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 24px; font-size: 13px;">
      <div>
        <div style="font-size: 11px; text-transform: uppercase; letter-spacing: 1px; color: #78716c; font-weight: bold;">ACCOUNT BILLED</div>
        <div style="font-size: 16px; font-weight: bold; margin-top: 4px;">{client.get("name", "Client Name")}</div>
        {f'<div style="font-style: italic;">{client.get("company")}</div>' if client.get("company") else ''}
        <div style="color: #57534e; margin-top: 4px; font-size: 12px;">{client.get("address")} &bull; {client.get("email")}</div>
      </div>
      <div style="text-align: right;">
        {paid_badge_html}
        <div style="font-size: 14px; font-weight: bold;">REF: #{invoice_number}</div>
        <div style="font-size: 12px; color: #57534e; margin-top: 2px;">Issue Date: <strong>{issue_date}</strong></div>
        <div style="font-size: 12px; color: #57534e;">Settlement Date: <strong>{due_date}</strong></div>
      </div>
    </div>

    <!-- Formal Hairline Table -->
    <table style="margin-bottom: 20px;">
      <thead>
        <tr style="border-top: 2px solid #1c1917; border-bottom: 2px solid #1c1917; text-transform: uppercase; font-size: 11px; letter-spacing: 1px;">
          <th style="padding: 10px 8px; text-align: left;">Particulars</th>
          <th style="padding: 10px 8px; text-align: center; width: 60px;">Units</th>
          <th style="padding: 10px 8px; text-align: right; width: 110px;">Unit Rate</th>
          <th style="padding: 10px 8px; text-align: right; width: 120px;">Total Due</th>
        </tr>
      </thead>
      <tbody>
        {item_rows}
      </tbody>
    </table>

    {totals_html}
    {payment_info_html}

    <!-- Tear-off Remittance Slip -->
    <div style="margin-top: 40px; border-top: 2px dashed #78716c; padding-top: 18px; font-size: 11px; color: #78716c;">
      <div style="text-align: center; letter-spacing: 2px; text-transform: uppercase; font-weight: bold; margin-bottom: 8px;">&mdash; TEAR ALONG PERFORATION & RETURN WITH REMITTANCE &mdash;</div>
      <div style="display: flex; justify-content: space-between;">
        <span>Client: <strong>{client.get("name")}</strong></span>
        <span>Invoice: <strong>#{invoice_number}</strong></span>
        <span>Remittance Amount: <strong>{currency}{grand_total:,.2f}</strong></span>
      </div>
    </div>
  </div>
</body>
</html>"""

    # ==========================================
    # 6. PURE MINIMALIST (SWISS HERO TYPOGRAPHY)
    # ==========================================
    elif template_id == "minimal":
        item_rows = build_item_rows()
        return f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <title>Invoice {invoice_number}</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #ffffff; margin: 0; padding: 40px 20px; color: #0f172a; }}
    .invoice-box {{ max-width: 820px; margin: 0 auto; }}
    table {{ width: 100%; border-collapse: collapse; }}
    @media print {{ body {{ padding: 0 !important; }} }}
  </style>
</head>
<body>
  <div class="invoice-box">
    <!-- Massive Hero Total Header -->
    <div style="display: flex; justify-content: space-between; align-items: flex-end; padding-bottom: 32px; border-bottom: 2px solid #0f172a; margin-bottom: 36px;">
      <div>
        <div style="display: flex; align-items: center; gap: 12px; margin-bottom: 8px;">
          {company_logo_html}
          <span style="font-size: 11px; font-weight: 800; letter-spacing: 1.5px; text-transform: uppercase; color: #94a3b8;">INVOICE STATEMENT</span>
        </div>
        <h1 style="margin: 0; font-size: 46px; font-weight: 900; color: {accent_color}; letter-spacing: -1px; line-height: 1;">
          {currency}{grand_total:,.2f}
        </h1>
        <div style="font-size: 13px; color: #64748b; margin-top: 8px;">
          Invoice <strong>#{invoice_number}</strong> &bull; Due by <strong>{due_date}</strong>
        </div>
      </div>
      <div style="text-align: right;">
        {paid_badge_html}
        <div style="font-size: 12px; color: #94a3b8; margin-top: 6px;">Issued: {issue_date}</div>
      </div>
    </div>

    <!-- Parties Grid -->
    <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 32px; margin-bottom: 36px; font-size: 13px;">
      <div>
        <span style="font-size: 10px; font-weight: 800; text-transform: uppercase; letter-spacing: 1px; color: #94a3b8; display: block; margin-bottom: 4px;">From</span>
        <div style="font-size: 15px; font-weight: 800; color: #0f172a;">{company.get("name", "Company Name")}</div>
        <div style="color: #64748b; margin-top: 4px; line-height: 1.5;">
          {f'<div>{company.get("address")}</div>' if company.get("address") else ''}
          {f'<div>{company.get("email")} &bull; {company.get("phone")}</div>' if company.get("email") else ''}
          {f'<div>Tax ID: {company.get("tax_id")}</div>' if company.get("tax_id") else ''}
        </div>
      </div>
      <div>
        <div style="display: flex; justify-content: space-between; align-items: flex-start;">
          <span style="font-size: 10px; font-weight: 800; text-transform: uppercase; letter-spacing: 1px; color: #94a3b8; display: block; margin-bottom: 4px;">Billed To</span>
          {client_logo_html}
        </div>
        <div style="font-size: 15px; font-weight: 800; color: #0f172a;">{client.get("name", "Client Name")}</div>
        {f'<div style="font-size: 13px; font-weight: 600; color: #334155;">{client.get("company")}</div>' if client.get("company") else ''}
        <div style="color: #64748b; margin-top: 4px; line-height: 1.5;">
          {f'<div>{client.get("address")}</div>' if client.get("address") else ''}
          {f'<div>{client.get("email")} &bull; {client.get("phone")}</div>' if client.get("email") else ''}
        </div>
      </div>
    </div>

    <!-- Minimal Hairline Table -->
    <table style="margin-bottom: 24px;">
      <thead>
        <tr style="border-bottom: 2px solid #0f172a; font-size: 11px; text-transform: uppercase; color: #64748b; letter-spacing: 0.5px;">
          <th style="padding: 10px 0; text-align: left;">Item</th>
          <th style="padding: 10px 0; text-align: center; width: 60px;">Qty</th>
          <th style="padding: 10px 0; text-align: right; width: 100px;">Price</th>
          <th style="padding: 10px 0; text-align: right; width: 120px;">Amount</th>
        </tr>
      </thead>
      <tbody>
        {item_rows}
      </tbody>
    </table>

    {totals_html}
    {payment_info_html}
    {notes_html}
    {terms_html}
    {footer_html}
  </div>
</body>
</html>"""

    # ==========================================
    # 7. CORPORATE TEMPLATE (FULL BANNER & DOSSIERS)
    # ==========================================
    elif template_id == "corporate":
        item_rows = build_item_rows(is_alt=True)
        return f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <title>Invoice {invoice_number}</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Arial, sans-serif; background: #f8fafc; margin: 0; padding: 30px 15px; color: #0f172a; }}
    .invoice-box {{ max-width: 820px; margin: 0 auto; background: #ffffff; border-radius: 4px; box-shadow: 0 4px 6px -1px rgba(0,0,0,0.06); border: 1px solid #cbd5e1; overflow: hidden; }}
    table {{ width: 100%; border-collapse: collapse; }}
    @media print {{ body {{ padding: 0 !important; background: #fff !important; }} .invoice-box {{ box-shadow: none !important; border: none !important; }} }}
  </style>
</head>
<body>
  <div class="invoice-box">
    <!-- Corporate Header Banner -->
    <div style="background: {accent_color}; color: #ffffff; padding: 24px 32px; display: flex; justify-content: space-between; align-items: center;">
      <div>
        {f'<div style="background: #ffffff; padding: 6px 10px; border-radius: 4px; display: inline-block; margin-bottom: 8px;">{company_logo_html}</div>' if company_logo else ''}
        <h1 style="margin: 0; font-size: 26px; font-weight: 900; letter-spacing: 0.5px;">COMMERCIAL INVOICE</h1>
        <div style="font-size: 14px; opacity: 0.9; margin-top: 2px; font-weight: 600;">#{invoice_number}</div>
      </div>
      <div style="text-align: right;">
        {paid_badge_html}
        <div style="font-size: 13px; margin-top: 8px; opacity: 0.95;">
          <div>Issued: <strong>{issue_date}</strong></div>
          <div>Due: <strong>{due_date}</strong></div>
        </div>
      </div>
    </div>

    <div style="padding: 32px;">
      <!-- Corporate Two-Box Issuer & Client -->
      <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 20px; margin-bottom: 28px;">
        <div style="background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 6px; padding: 16px;">
          <div style="font-size: 10px; font-weight: 800; text-transform: uppercase; color: {accent_color}; letter-spacing: 0.5px; margin-bottom: 6px;">[ VENDOR / ISSUER ]</div>
          <div style="font-size: 15px; font-weight: 800; color: #0f172a;">{company.get("name", "Company Name")}</div>
          <div style="font-size: 12px; color: #64748b; margin-top: 4px; line-height: 1.5;">
            {f'<div>{company.get("address")}</div>' if company.get("address") else ''}
            {f'<div>Email: {company.get("email")}</div>' if company.get("email") else ''}
            {f'<div>Phone: {company.get("phone")}</div>' if company.get("phone") else ''}
            {f'<div>Tax ID: {company.get("tax_id")}</div>' if company.get("tax_id") else ''}
          </div>
        </div>

        <div style="background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 6px; padding: 16px;">
          <div style="display: flex; justify-content: space-between; align-items: flex-start;">
            <div style="font-size: 10px; font-weight: 800; text-transform: uppercase; color: {accent_color}; letter-spacing: 0.5px; margin-bottom: 6px;">[ RECIPIENT / CLIENT ]</div>
            {client_logo_html}
          </div>
          <div style="font-size: 15px; font-weight: 800; color: #0f172a;">{client.get("name", "Client Name")}</div>
          {f'<div style="font-size: 13px; font-weight: 600; color: #334155;">{client.get("company")}</div>' if client.get("company") else ''}
          <div style="font-size: 12px; color: #64748b; margin-top: 4px; line-height: 1.5;">
            {f'<div>{client.get("address")}</div>' if client.get("address") else ''}
            {f'<div>Email: {client.get("email")}</div>' if client.get("email") else ''}
            {f'<div>Phone: {client.get("phone")}</div>' if client.get("phone") else ''}
          </div>
        </div>
      </div>

      <!-- Line Items Table -->
      <div style="border: 1px solid #cbd5e1; border-radius: 4px; overflow: hidden; margin-bottom: 24px;">
        <table>
          <thead>
            <tr style="background: #0f172a; color: #ffffff; text-transform: uppercase; font-size: 11px; letter-spacing: 0.5px;">
              <th style="padding: 12px 14px; text-align: left;">Item Description</th>
              <th style="padding: 12px 14px; text-align: center; width: 60px;">Qty</th>
              <th style="padding: 12px 14px; text-align: right; width: 110px;">Unit Price</th>
              <th style="padding: 12px 14px; text-align: right; width: 120px;">Amount</th>
            </tr>
          </thead>
          <tbody>
            {item_rows}
          </tbody>
        </table>
      </div>

      {totals_html}
      {payment_info_html}
      {notes_html}
      {terms_html}
      {footer_html}
    </div>
  </div>
</body>
</html>"""

    # ==========================================
    # 8. DEVELOPER / SAAS (TECH CYBER) TEMPLATE
    # ==========================================
    elif template_id == "tech_cyber":
        item_rows = build_item_rows(is_alt=True, is_mono=True)
        return f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <title>Invoice {invoice_number}</title>
  <style>
    body {{ font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; background: #020617; margin: 0; padding: 30px 15px; color: #e2e8f0; }}
    .invoice-box {{ max-width: 820px; margin: 0 auto; background: #0f172a; border-radius: 12px; box-shadow: 0 10px 25px -5px rgba(0,0,0,0.5); border: 1px solid #334155; overflow: hidden; }}
    table {{ width: 100%; border-collapse: collapse; }}
    @media print {{ body {{ padding: 0 !important; }} }}
  </style>
</head>
<body>
  <div class="invoice-box">
    <!-- Tech Terminal Bar -->
    <div style="background: #020617; color: #38bdf8; padding: 14px 20px; font-size: 12px; display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid #334155;">
      <div style="display: flex; align-items: center; gap: 8px;">
        <span style="display: inline-block; width: 10px; height: 10px; border-radius: 50%; background: #ef4444;"></span>
        <span style="display: inline-block; width: 10px; height: 10px; border-radius: 50%; background: #eab308;"></span>
        <span style="display: inline-block; width: 10px; height: 10px; border-radius: 50%; background: #22c55e; margin-right: 8px;"></span>
        <span style="color: #ffffff; font-weight: bold;">bash: ~/invoices/{invoice_number}.json</span>
      </div>
      {paid_badge_html}
    </div>

    <div style="padding: 32px;">
      <!-- Tech JSON Spec Blocks -->
      <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 20px; margin-bottom: 28px;">
        <div style="background: #1e293b; padding: 16px; border-radius: 8px; border: 1px solid #334155;">
          <div style="display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 6px;">
            <span style="color: #38bdf8; font-size: 11px; font-weight: bold;">// SOURCE_PAYEE</span>
            {company_logo_html}
          </div>
          <div style="color: #f1f5f9; font-weight: bold; font-size: 14px;">"{company.get("name", "Provider")}"</div>
          <div style="color: #94a3b8; font-size: 11px; margin-top: 4px;">
            {f'<div>addr: {company.get("address")}</div>' if company.get("address") else ''}
            {f'<div>contact: {company.get("email")} | {company.get("phone")}</div>' if company.get("email") else ''}
            {f'<div>tax_id: {company.get("tax_id")}</div>' if company.get("tax_id") else ''}
          </div>
        </div>

        <div style="background: #1e293b; padding: 16px; border-radius: 8px; border: 1px solid #334155;">
          <div style="display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 6px;">
            <span style="color: #c084fc; font-size: 11px; font-weight: bold;">// TARGET_RECIPIENT</span>
            {client_logo_html}
          </div>
          <div style="color: #f1f5f9; font-weight: bold; font-size: 14px;">"{client.get("name", "Client")}"</div>
          {f'<div style="color: #94a3b8; font-size: 11px;">{client.get("company")}</div>' if client.get("company") else ''}
          <div style="color: #94a3b8; font-size: 11px; margin-top: 4px;">
            {f'<div>email: {client.get("email")}</div>' if client.get("email") else ''}
            <div>timestamps: [created: {issue_date} &bull; due: {due_date}]</div>
          </div>
        </div>
      </div>

      <div style="border: 1px solid #334155; border-radius: 8px; overflow: hidden; margin-bottom: 24px; background: #020617;">
        <table>
          <thead>
            <tr style="background: #1e293b; color: #94a3b8; font-size: 11px; border-bottom: 1px solid #334155;">
              <th style="padding: 10px 14px; text-align: left;">// item_manifest</th>
              <th style="padding: 10px 14px; text-align: center; width: 60px;">count</th>
              <th style="padding: 10px 14px; text-align: right; width: 110px;">unit_rate</th>
              <th style="padding: 10px 14px; text-align: right; width: 120px;">eval_total</th>
            </tr>
          </thead>
          <tbody>
            {item_rows}
          </tbody>
        </table>
      </div>

      {totals_html}
      {payment_info_html}
      {notes_html}
      {terms_html}
      {footer_html}
    </div>
  </div>
</body>
</html>"""

    # ==========================================
    # 9. THERMAL RECEIPT / POS TEMPLATE
    # ==========================================
    elif template_id == "pos_receipt":
        item_rows = build_item_rows(is_mono=True)
        return f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <title>Receipt {invoice_number}</title>
  <style>
    body {{ font-family: "Courier New", Courier, monospace; background: #e2e8f0; margin: 0; padding: 30px 15px; color: #1e293b; }}
    .invoice-box {{ max-width: 540px; margin: 0 auto; background: #ffffff; padding: 32px 28px; border: 2px dashed #94a3b8; box-shadow: 0 4px 6px -1px rgba(0,0,0,0.05); }}
    table {{ width: 100%; border-collapse: collapse; }}
    @media print {{ body {{ padding: 0 !important; background: #fff !important; }} .invoice-box {{ border: 1px dashed #000 !important; box-shadow: none !important; }} }}
  </style>
</head>
<body>
  <div class="invoice-box">
    <div style="text-align: center; border-bottom: 2px dashed #cbd5e1; padding-bottom: 18px; margin-bottom: 18px;">
      {f'<div style="display: flex; justify-content: center; margin-bottom: 6px;">{company_logo_html}</div>' if company_logo else ''}
      <h2 style="margin: 0; font-size: 20px; font-weight: 900; letter-spacing: 1px;">{company.get("name", "Store Receipt")}</h2>
      <div style="font-size: 12px; color: #64748b; margin-top: 4px;">
        {f'<div>{company.get("address")}</div>' if company.get("address") else ''}
        {f'<div>Tel: {company.get("phone")}</div>' if company.get("phone") else ''}
      </div>
      <div style="font-size: 13px; font-weight: 700; margin-top: 8px;">*** SALES RECEIPT ***</div>
      <div style="font-size: 12px; color: #475569;">REC #{invoice_number} &bull; {issue_date}</div>
      {paid_badge_html}
    </div>

    <div style="display: flex; justify-content: space-between; align-items: center; border-bottom: 1px dashed #cbd5e1; padding-bottom: 12px; margin-bottom: 16px; font-size: 12px;">
      <div>
        <div><strong>CUSTOMER:</strong> {client.get("name", "Guest")}</div>
        {f'<div>{client.get("company")}</div>' if client.get("company") else ''}
      </div>
      {client_logo_html}
    </div>

    <table>
      <thead>
        <tr style="border-bottom: 1px dashed #000; font-size: 11px; text-transform: uppercase;">
          <th style="padding: 6px 0; text-align: left;">Item</th>
          <th style="padding: 6px 0; text-align: center; width: 40px;">Qty</th>
          <th style="padding: 6px 0; text-align: right; width: 80px;">Price</th>
          <th style="padding: 6px 0; text-align: right; width: 90px;">Total</th>
        </tr>
      </thead>
      <tbody>
        {item_rows}
      </tbody>
    </table>

    <div style="border-top: 2px dashed #000; margin-top: 14px; padding-top: 10px;">
      {totals_html}
    </div>

    {payment_info_html}

    <div style="text-align: center; margin-top: 24px; padding-top: 16px; border-top: 1px dashed #cbd5e1; font-size: 12px; color: #64748b;">
      <div>*** THANK YOU FOR YOUR BUSINESS ***</div>
      <div style="font-size: 10px; margin-top: 4px;">Please keep this receipt for warranty and tax purposes.</div>
    </div>
  </div>
</body>
</html>"""

    # ==========================================
    # 10. LUXURY STUDIO / SERIF (ELEGANT)
    # ==========================================
    elif template_id == "elegant":
        item_rows = build_item_rows()
        return f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <title>Invoice {invoice_number}</title>
  <style>
    body {{ font-family: Georgia, "Times New Roman", Times, serif; background: #fafaf9; margin: 0; padding: 40px 15px; color: #1c1917; }}
    .invoice-box {{ max-width: 820px; margin: 0 auto; background: #ffffff; padding: 48px; border: 1px solid #e7e5e4; box-shadow: 0 4px 6px -1px rgba(0,0,0,0.03); }}
    table {{ width: 100%; border-collapse: collapse; }}
    @media print {{ body {{ padding: 0 !important; background: #fff !important; }} }}
  </style>
</head>
<body>
  <div class="invoice-box">
    <div style="text-align: center; border-bottom: 3px double {accent_color}; padding-bottom: 24px; margin-bottom: 32px;">
      {f'<div style="display: flex; justify-content: center; margin-bottom: 10px;">{company_logo_html}</div>' if company_logo else ''}
      <h1 style="margin: 0; font-size: 26px; font-weight: 400; letter-spacing: 3px; text-transform: uppercase;">{company.get("name", "Studio & Atelier")}</h1>
      <div style="font-size: 13px; color: #78716c; font-style: italic; margin-top: 4px;">
        {company.get("address")}
      </div>
      <div style="font-size: 12px; letter-spacing: 3px; text-transform: uppercase; color: {accent_color}; font-weight: 700; margin-top: 12px;">
        I N V O I C E   N O .   {invoice_number}
      </div>
      <div style="font-size: 12px; color: #78716c; margin-top: 4px;">Date: {issue_date} &bull; Due: {due_date}</div>
      {paid_badge_html}
    </div>

    <div style="display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 32px; background: #fdfbf7; padding: 18px 24px; border-radius: 8px; border: 1px solid #f2ede4;">
      <div>
        <div style="font-size: 11px; letter-spacing: 2px; text-transform: uppercase; color: #a8a29e; margin-bottom: 6px;">P R E P A R E D   E X C L U S I V E L Y   F O R</div>
        <div style="font-size: 18px; font-weight: 600;">{client.get("name", "Valued Client")}</div>
        {f'<div style="font-size: 14px; color: #57534e; font-style: italic;">{client.get("company")}</div>' if client.get("company") else ''}
        <div style="font-size: 13px; color: #78716c; margin-top: 4px; line-height: 1.4;">
          {f'<div>{client.get("address")}</div>' if client.get("address") else ''}
          {f'<div>{client.get("email")}</div>' if client.get("email") else ''}
        </div>
      </div>
      {client_logo_html}
    </div>

    <div style="margin-bottom: 32px;">
      <table>
        <thead>
          <tr style="border-bottom: 2px solid #1c1917; font-size: 12px; letter-spacing: 1.5px; text-transform: uppercase;">
            <th style="padding: 12px 10px; text-align: left; font-weight: 600;">Description</th>
            <th style="padding: 12px 10px; text-align: center; width: 60px;">Qty</th>
            <th style="padding: 12px 10px; text-align: right; width: 110px;">Unit Price</th>
            <th style="padding: 12px 10px; text-align: right; width: 120px;">Amount</th>
          </tr>
        </thead>
        <tbody>
          {item_rows}
        </tbody>
      </table>
    </div>

    {totals_html}
    {payment_info_html}
    {notes_html}
    {terms_html}
    {footer_html}
  </div>
</body>
</html>"""

    # ==========================================
    # 11. EXECUTIVE SUITE TEMPLATE
    # ==========================================
    elif template_id == "executive":
        item_rows = build_item_rows(is_alt=False)
        return f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <title>Invoice {invoice_number}</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #f8fafc; margin: 0; padding: 30px 15px; color: #0f172a; }}
    .invoice-box {{ max-width: 820px; margin: 0 auto; background: #ffffff; border-radius: 12px; box-shadow: 0 4px 6px -1px rgba(0,0,0,0.06); border: 1px solid #e2e8f0; overflow: hidden; }}
    table {{ width: 100%; border-collapse: collapse; }}
    @media print {{ body {{ padding: 0 !important; background: #fff !important; }} .invoice-box {{ box-shadow: none !important; border: none !important; }} }}
  </style>
</head>
<body>
  <div class="invoice-box">
    <div style="padding: 36px 40px 24px; border-bottom: 2px solid #e2e8f0;">
      <div style="display: flex; justify-content: space-between; align-items: flex-start;">
        <div>
          {company_logo_html}
          <h2 style="margin: 0; font-size: 26px; font-weight: 900; color: #0f172a; letter-spacing: -0.5px;">{company.get("name", "Executive Business")}</h2>
          <div style="font-size: 13px; color: #64748b; margin-top: 6px; line-height: 1.4;">
            {f'<div>{company.get("address")}</div>' if company.get("address") else ''}
            {f'<div>{company.get("email")} &bull; {company.get("phone")}</div>' if company.get("email") else ''}
          </div>
        </div>
        <div style="background: #0f172a; color: #ffffff; padding: 18px 24px; border-radius: 10px; text-align: right; min-width: 180px; box-shadow: 0 4px 6px -1px rgba(0,0,0,0.1);">
          {paid_badge_html}
          <div style="font-size: 10px; font-weight: 800; text-transform: uppercase; color: #cbd5e1; letter-spacing: 1px;">OFFICIAL INVOICE</div>
          <h1 style="margin: 4px 0 0; font-size: 22px; font-weight: 900; color: #ffffff;">#{invoice_number}</h1>
          <div style="font-size: 12px; color: #94a3b8; margin-top: 4px;">Due: {due_date}</div>
        </div>
      </div>
    </div>

    <div style="padding: 30px 40px;">
      <div style="display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 28px; background: #f8fafc; border-left: 4px solid {accent_color}; padding: 18px 20px; border-radius: 0 8px 8px 0;">
        <div>
          <div style="font-size: 10px; font-weight: 800; text-transform: uppercase; color: #64748b; letter-spacing: 0.5px; margin-bottom: 4px;">Attention: Billed Client</div>
          <div style="font-size: 16px; font-weight: 800; color: #0f172a;">{client.get("name", "Client Name")}</div>
          {f'<div style="font-size: 14px; font-weight: 600; color: #334155;">{client.get("company")}</div>' if client.get("company") else ''}
          <div style="font-size: 12px; color: #64748b; margin-top: 4px;">
            {f'<div>{client.get("address")}</div>' if client.get("address") else ''}
            {f'<div>{client.get("email")} &bull; {client.get("phone")}</div>' if client.get("email") else ''}
          </div>
        </div>
        {client_logo_html}
      </div>

      <div style="border-radius: 8px; overflow: hidden; border: 1px solid #e2e8f0; margin-bottom: 24px;">
        <table>
          <thead>
            <tr style="background: {accent_color}; color: #ffffff; text-transform: uppercase; font-size: 11px; font-weight: 800; letter-spacing: 0.5px;">
              <th style="padding: 14px; text-align: left;">Scope / Deliverables</th>
              <th style="padding: 14px; text-align: center; width: 60px;">Qty</th>
              <th style="padding: 14px; text-align: right; width: 110px;">Rate</th>
              <th style="padding: 14px; text-align: right; width: 120px;">Total</th>
            </tr>
          </thead>
          <tbody>
            {item_rows}
          </tbody>
        </table>
      </div>

      {totals_html}
      {payment_info_html}
      {notes_html}
      {terms_html}
      {footer_html}
    </div>
  </div>
</body>
</html>"""

    # ==========================================
    # 12. DEFAULT: MODERN MINIMAL
    # ==========================================
    else:
        item_rows = build_item_rows()
        return f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <title>Invoice {invoice_number}</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; background: #f1f5f9; margin: 0; padding: 30px 15px; color: #0f172a; }}
    .invoice-box {{ max-width: 820px; margin: 0 auto; background: #ffffff; padding: 40px; border-radius: 12px; box-shadow: 0 4px 6px -1px rgba(0,0,0,0.05); border: 1px solid #e2e8f0; border-top: 4px solid {accent_color}; }}
    table {{ width: 100%; border-collapse: collapse; }}
    @media print {{ body {{ padding: 0 !important; background: #fff !important; }} .invoice-box {{ box-shadow: none !important; border: none !important; }} }}
  </style>
</head>
<body>
  <div class="invoice-box">
    <!-- Header -->
    <div style="display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 32px; border-bottom: 1px solid #f1f5f9; padding-bottom: 24px;">
      <div>
        {company_logo_html}
        <h2 style="margin: 0; font-size: 24px; font-weight: 800; color: #0f172a;">{company.get("name", "Company Name")}</h2>
        <div style="font-size: 13px; color: #64748b; margin-top: 6px; line-height: 1.4;">
          {f'<div>{company.get("address")}</div>' if company.get("address") else ''}
          {f'<div>Email: {company.get("email")}</div>' if company.get("email") else ''}
          {f'<div>Phone: {company.get("phone")}</div>' if company.get("phone") else ''}
          {f'<div>Tax ID / GST: {company.get("tax_id")}</div>' if company.get("tax_id") else ''}
        </div>
      </div>
      <div style="text-align: right;">
        {paid_badge_html}
        <h1 style="margin: 0; font-size: 28px; font-weight: 900; color: {accent_color}; letter-spacing: -0.5px;">INVOICE</h1>
        <div style="font-size: 14px; font-weight: 700; color: #1e293b; margin-top: 4px;">#{invoice_number}</div>
        <div style="font-size: 13px; color: #64748b; margin-top: 6px;">
          <div>Issue Date: <strong>{issue_date}</strong></div>
          <div>Due Date: <strong>{due_date}</strong></div>
        </div>
      </div>
    </div>

    <!-- Bill To Details with client logo -->
    <div style="display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 28px;">
      <div style="width: 50%;">
        <div style="font-size: 11px; font-weight: 800; text-transform: uppercase; color: #64748b; letter-spacing: 0.5px; margin-bottom: 6px;">Billed To</div>
        <div style="font-size: 16px; font-weight: 700; color: #0f172a;">{client.get("name", "Client Name")}</div>
        {f'<div style="font-size: 14px; font-weight: 500; color: #334155;">{client.get("company")}</div>' if client.get("company") else ''}
        <div style="font-size: 13px; color: #64748b; margin-top: 4px; line-height: 1.4;">
          {f'<div>{client.get("address")}</div>' if client.get("address") else ''}
          {f'<div>Email: {client.get("email")}</div>' if client.get("email") else ''}
          {f'<div>Phone: {client.get("phone")}</div>' if client.get("phone") else ''}
        </div>
      </div>
      {client_logo_html}
    </div>

    <!-- Line Items Table -->
    <div style="border-radius: 8px; overflow: hidden; border: 1px solid #e2e8f0; margin-bottom: 24px;">
      <table>
        <thead>
          <tr style="background: #f8fafc; border-bottom: 2px solid #e2e8f0;">
            <th style="padding: 12px 14px; text-align: left; font-size: 12px; font-weight: 700; color: #475569; text-transform: uppercase;">Description</th>
            <th style="padding: 12px 14px; text-align: center; font-size: 12px; font-weight: 700; color: #475569; text-transform: uppercase; width: 60px;">Qty</th>
            <th style="padding: 12px 14px; text-align: right; font-size: 12px; font-weight: 700; color: #475569; text-transform: uppercase; width: 100px;">Price</th>
            <th style="padding: 12px 14px; text-align: right; font-size: 12px; font-weight: 700; color: #475569; text-transform: uppercase; width: 110px;">Amount</th>
          </tr>
        </thead>
        <tbody>
          {item_rows}
        </tbody>
      </table>
    </div>

    {totals_html}
    {payment_info_html}
    {notes_html}
    {terms_html}
    {footer_html}
  </div>
</body>
</html>"""


def _render_pdf_sync_playwright(html_content: str) -> bytes:
    """Runs Playwright Sync API inside a clean worker thread (works even under Windows SelectorEventLoop)."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.set_content(html_content, wait_until="load")
        pdf_bytes = page.pdf(
            format="A4",
            print_background=True,
            scale=0.88,
            margin={"top": "8mm", "bottom": "8mm", "left": "8mm", "right": "8mm"},
        )
        browser.close()
        return pdf_bytes


async def render_invoice_pdf_async(invoice: Dict[str, Any]) -> bytes:
    """
    Renders invoice HTML and generates a real binary PDF document asynchronously
    using Playwright headless Chromium in a worker thread for pixel-perfect conversion
    (compatible with Windows uvicorn --reload SelectorEventLoop).
    """
    import asyncio
    from concurrent.futures import ThreadPoolExecutor

    html_content = render_invoice_html(invoice)

    # 1. Playwright Sync API in worker thread (works on all event loops including Windows SelectorEventLoop)
    try:
        loop = asyncio.get_running_loop()
        with ThreadPoolExecutor(max_workers=1) as pool:
            pdf_bytes = await loop.run_in_executor(pool, _render_pdf_sync_playwright, html_content)
        if pdf_bytes and pdf_bytes.startswith(b"%PDF"):
            return pdf_bytes
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning(f"Playwright threaded PDF generation failed: {e}")

    # 2. Playwright Async API fallback
    try:
        from playwright.async_api import async_playwright
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page()
            await page.set_content(html_content, wait_until="load")
            pdf_bytes = await page.pdf(
                format="A4",
                print_background=True,
                margin={"top": "10mm", "bottom": "10mm", "left": "10mm", "right": "10mm"},
            )
            await browser.close()
            if pdf_bytes and pdf_bytes.startswith(b"%PDF"):
                return pdf_bytes
    except Exception as e2:
        raise RuntimeError(f"PDF generation failed: {e2}")

    raise RuntimeError("PDF generation failed: empty output")


def render_invoice_pdf(invoice: Dict[str, Any]) -> bytes:
    """
    Synchronous wrapper for render_invoice_pdf_async.
    Safely runs in a worker thread if an asyncio event loop is already running.
    """
    import asyncio
    try:
        asyncio.get_running_loop()
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(asyncio.run, render_invoice_pdf_async(invoice)).result()
    except RuntimeError:
        return asyncio.run(render_invoice_pdf_async(invoice))
