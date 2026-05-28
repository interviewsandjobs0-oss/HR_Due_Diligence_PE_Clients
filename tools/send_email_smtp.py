"""
Send the PE Due Diligence PDF via Gmail SMTP using an App Password.
Usage: python tools/send_email_smtp.py --from-email you@gmail.com --app-password "xxxx xxxx xxxx xxxx"
The App Password is a 16-char code from myaccount.google.com/apppasswords (no 2FA needed for recipient).
"""
import smtplib
import ssl
import os
import sys
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.base import MIMEBase
from email import encoders
from pathlib import Path
from datetime import datetime

import click
from dotenv import load_dotenv

load_dotenv()


def build_html_body(target: str, key_stats: dict, date: str) -> str:
    rows = "".join(
        f"<tr><td style='padding:7px 14px;color:#6B7280;font-size:13px'>{k}</td>"
        f"<td style='padding:7px 14px;font-weight:bold;color:#1B3A6B;font-size:13px'>{v}</td></tr>"
        for k, v in key_stats.items()
    )
    return f"""
    <html><body style="font-family:Arial,sans-serif;max-width:680px;margin:auto;color:#1F2937">
      <div style="background:#1B3A6B;padding:28px 32px;border-radius:8px 8px 0 0">
        <h1 style="color:white;margin:0;font-size:22px">PE Human Capital Due Diligence</h1>
        <p style="color:#B0CFE0;margin:8px 0 0">{target.capitalize()} &mdash; {date}</p>
      </div>
      <div style="border:1px solid #E5E7EB;border-top:none;padding:24px 32px;border-radius:0 0 8px 8px">
        <p style="color:#374151">Your automated HR Due Diligence report is attached. The deck is ready to present to PE clients.</p>
        <table style="width:100%;border-collapse:collapse;margin:16px 0;background:#F9FAFB;border-radius:6px">{rows}</table>
        <p style="font-size:12px;color:#9CA3AF;margin-top:24px;border-top:1px solid #E5E7EB;padding-top:16px">
          <strong>Confidential.</strong> For authorized recipient use only.
          Data sourced from LinkedIn, Glassdoor, Indeed, Crunchbase and public news sources.
        </p>
      </div>
    </body></html>"""


@click.command()
@click.option("--from-email", required=True, help="Your Gmail address (sender)")
@click.option("--app-password", required=True, help="16-char Gmail App Password (spaces OK)")
@click.option("--to-email", default=os.getenv("RECIPIENT_EMAIL", ""), show_default=True)
@click.option("--pdf", default=".tmp/pe_hr_diligence_report.pdf", show_default=True)
@click.option("--target", default="", show_default=True)
def main(from_email: str, app_password: str, to_email: str, pdf: str, target: str):
    app_password = app_password.replace(" ", "")  # strip spaces if user copied with spaces

    # Validate PDF
    pdf_path = Path(pdf)
    if not pdf_path.exists():
        print(f"ERROR: PDF not found at {pdf}")
        sys.exit(1)
    pdf_size_kb = pdf_path.stat().st_size // 1024
    print(f"PDF: {pdf_path.name} ({pdf_size_kb}KB)")

    date_str = datetime.now().strftime("%B %d, %Y")
    key_stats = {
        "Target Company": target.capitalize(),
        "Report Date": date_str,
    }

    # Build message
    msg = MIMEMultipart("alternative")
    msg["From"] = from_email
    msg["To"] = to_email
    msg["Subject"] = f"PE HR Due Diligence — {target.capitalize()} | {date_str}"

    html_body = build_html_body(target, key_stats, date_str)
    msg.attach(MIMEText(f"PE HR Due Diligence — {target.capitalize()} — {date_str}. See attached PDF.", "plain"))
    msg.attach(MIMEText(html_body, "html"))

    # Attach PDF
    with open(pdf_path, "rb") as f:
        part = MIMEBase("application", "octet-stream")
        part.set_payload(f.read())
    encoders.encode_base64(part)
    part.add_header("Content-Disposition", f'attachment; filename="{pdf_path.name}"')
    msg.attach(part)

    # Send via Gmail SMTP
    print(f"Connecting to smtp.gmail.com:465...")
    context = ssl.create_default_context()
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=context) as server:
        server.login(from_email, app_password)
        server.sendmail(from_email, to_email, msg.as_string())

    print(f"Email sent successfully to {to_email}")
    print(f"Subject: PE HR Due Diligence — {target.capitalize()} | {date_str}")


if __name__ == "__main__":
    main()
