"""
Prepare the email payload for Gmail MCP delivery.
Validates the PDF, encodes it as base64, and prints a JSON payload.
The actual MCP send call is made by Claude (the agent) reading this output.
Also prepares the Google Drive upload metadata.
"""
import base64
import json
import os
import sys
from datetime import datetime
from pathlib import Path

import click
from dotenv import load_dotenv

load_dotenv()

MAX_ATTACHMENT_BYTES = 20 * 1024 * 1024  # 20MB safety margin


def validate_pdf(pdf_path: str) -> tuple[bool, str]:
    p = Path(pdf_path)
    if not p.exists():
        return False, f"PDF not found at {pdf_path}"
    size = p.stat().st_size
    if size < 10_000:
        return False, f"PDF is suspiciously small ({size} bytes) — likely generation error"
    if size > MAX_ATTACHMENT_BYTES:
        return False, f"PDF is {size / 1_048_576:.1f}MB — exceeds Gmail 20MB attachment limit"
    return True, "ok"


def build_email_html(
    target_company: str,
    report_date: str,
    key_stats: dict,
    drive_link: str | None,
) -> str:
    stats_rows = ""
    for label, value in key_stats.items():
        stats_rows += f"<tr><td style='padding:6px 12px;color:#6B7280;font-size:13px'>{label}</td><td style='padding:6px 12px;font-weight:bold;color:#1B3A6B;font-size:13px'>{value}</td></tr>"

    drive_section = ""
    if drive_link:
        drive_section = f"""
        <p style="margin:20px 0">
            <a href="{drive_link}" style="background:#1B3A6B;color:white;padding:10px 20px;border-radius:5px;text-decoration:none;font-weight:bold">
                Open in Google Drive
            </a>
        </p>"""

    return f"""
    <html><body style="font-family:Arial,sans-serif;max-width:680px;margin:auto;color:#1F2937">
        <div style="background:#1B3A6B;padding:28px 32px;border-radius:8px 8px 0 0">
            <h1 style="color:white;margin:0;font-size:22px">PE Human Capital Due Diligence</h1>
            <p style="color:#B0CFE0;margin:8px 0 0">{target_company.capitalize()} — {report_date}</p>
        </div>
        <div style="border:1px solid #E5E7EB;border-top:none;padding:24px 32px;border-radius:0 0 8px 8px">
            <p style="color:#374151">Your automated HR Due Diligence report is attached as a PDF and ready for presentation.</p>
            <table style="width:100%;border-collapse:collapse;margin:16px 0;background:#F9FAFB;border-radius:6px">
                {stats_rows}
            </table>
            {drive_section}
            <p style="font-size:12px;color:#9CA3AF;margin-top:24px;border-top:1px solid #E5E7EB;padding-top:16px">
                <strong>Confidential.</strong> This report is for authorized recipient use only.
                Data sourced from LinkedIn, Glassdoor, Indeed, Crunchbase, and public news sources.
                Figures should be validated against primary data sources before investment decisions.
            </p>
        </div>
    </body></html>
    """


def prepare_payload(
    pdf_path: str,
    recipient: str,
    target_company: str,
    dataset_path: str,
    drive_link: str | None = None,
) -> dict:
    report_date = datetime.now().strftime("%B %d, %Y")
    pdf_filename = Path(pdf_path).name

    # Load key stats for email body
    key_stats: dict[str, str] = {}
    try:
        with open(dataset_path, encoding="utf-8") as f:
            dataset = json.load(f)
        target_co = next(
            (c for c in dataset["companies"] if c["company"] == dataset["target"]),
            dataset["companies"][0] if dataset["companies"] else None,
        )
        if target_co:
            m = target_co["metrics"]
            key_stats = {
                "Overall Glassdoor Rating": f"{m.get('overall_rating') or 'N/A'} / 5.0",
                "Headcount": str(m.get("headcount") or m.get("headcount_range") or "N/A"),
                "YoY Growth": f"{m.get('yoy_growth_pct') or 'N/A'}%",
                "CEO Approval": f"{m.get('ceo_approval_pct') or 'N/A'}%",
                "Open Roles": str(m.get("open_jobs_count") or "N/A"),
                "Top Risks Identified": str(len(dataset.get("target_flags", {}).get("red_flags", []))),
            }
            key_stats["Companies Analyzed"] = ", ".join(c["company"].capitalize() for c in dataset["companies"])
    except Exception:
        key_stats = {"Report": pdf_filename}

    # Encode PDF
    with open(pdf_path, "rb") as f:
        pdf_b64 = base64.b64encode(f.read()).decode("utf-8")

    html_body = build_email_html(target_company, report_date, key_stats, drive_link)

    return {
        "to": recipient,
        "subject": f"PE HR Due Diligence — {target_company.capitalize()} | {report_date}",
        "body_html": html_body,
        "body_text": f"PE HR Due Diligence Report for {target_company.capitalize()} — {report_date}. See attached PDF.",
        "attachment": {
            "filename": pdf_filename,
            "content_type": "application/pdf",
            "data_base64": pdf_b64,
        },
        "drive_link": drive_link,
    }


def prepare_drive_upload(pdf_path: str, target_company: str) -> dict:
    """Prepare metadata for Google Drive upload (Claude calls the MCP directly)."""
    report_date = datetime.now().strftime("%Y-%m-%d")
    return {
        "file_path": pdf_path,
        "drive_filename": f"PE_HR_Due_Diligence_{target_company.capitalize()}_{report_date}.pdf",
        "mime_type": "application/pdf",
        "description": f"PE HR Due Diligence report for {target_company.capitalize()} — {report_date}. Automated analysis.",
    }


@click.command()
@click.option("--pdf", required=True, help="Path to generated PDF report")
@click.option("--recipient", required=True, help="Email recipient address")
@click.option("--target", required=True, help="Target company slug")
@click.option("--data", default=".tmp/master_dataset.json", help="Path to master_dataset.json")
@click.option("--drive-link", default="", help="Google Drive shareable link (if already uploaded)")
def main(pdf: str, recipient: str, target: str, data: str, drive_link: str):
    valid, msg = validate_pdf(pdf)
    if not valid:
        print(json.dumps({"error": msg, "status": "validation_failed"}))
        sys.exit(1)

    payload = prepare_payload(pdf, recipient, target, data, drive_link or None)
    drive_meta = prepare_drive_upload(pdf, target)

    output = {
        "status": "ready",
        "email_payload": payload,
        "drive_upload_metadata": drive_meta,
        "instructions": (
            "1. Call mcp__claude_ai_Google_Drive__create_file with drive_upload_metadata to upload PDF. "
            "2. Get the shareable link from the response. "
            "3. Call Gmail send with email_payload (include the drive link in the body). "
            "4. Confirm delivery."
        ),
    }

    # Print as JSON for agent to read
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
