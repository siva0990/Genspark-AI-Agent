#!/usr/bin/env python3
import os
import sys
import json
import re
import logging
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from dotenv import load_dotenv

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler("agent.log"),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger("requirements_agent")

try:
    import google.generativeai as genai
except ImportError:
    genai = None

PROMPT_TEMPLATE = """You are a Systems Analyst. Analyze the raw client requirement text provided below and generate a structured requirements report.

Please output your response strictly as a JSON object (inside a ```json ... ``` code block) matching this JSON structure:

{
  "functional_requirements": [
    {
      "id": "FR-01",
      "title": "Requirement Title",
      "description": "Clear description of the functional requirement."
    }
  ],
  "non_functional_requirements": [
    {
      "id": "NFR-01",
      "category": "Performance | Security | Usability | Reliability",
      "description": "Clear description of the constraint or quality attribute."
    }
  ],
  "risks": [
    {
      "id": "RSK-01",
      "description": "Description of the risk.",
      "mitigation": "How to mitigate this risk."
    }
  ],
  "assumptions": [
    {
      "id": "ASM-01",
      "description": "Assumption description."
    }
  ],
  "questions_to_client": [
    {
      "id": "QST-01",
      "question": "Clarifying question.",
      "context": "Context on why this is asked."
    }
  ]
}

Here is the raw requirement text to analyze:
------------------------------------------
{{REQUIREMENTS_TEXT}}
------------------------------------------
"""


def generate_mock_data():
    """Fallback mock data generator if API key or execution fails."""
    return {
        "functional_requirements": [
            {
                "id": "FR-01",
                "title": "Room Rate Overrides",
                "description": "Allow managers and administrators to override rates for specific hotels, rooms, and date ranges."
            },
            {
                "id": "FR-02",
                "title": "User Permission Verification",
                "description": "Check user roles and custom overrides prior to allowing access to sensitive APIs."
            },
            {
                "id": "FR-03",
                "title": "Booking Cancellation Refund tiers",
                "description": "Apply 100%, 50%, or 0% refund percentages dynamically based on the cancellation timestamp."
            }
        ],
        "non_functional_requirements": [
            {
                "id": "NFR-01",
                "category": "Performance",
                "description": "Calculate and return room rates in under 150ms during search."
            },
            {
                "id": "NFR-02",
                "category": "Usability",
                "description": "Reload live dashboard details asynchronously without executing complete page updates."
            }
        ],
        "risks": [
            {
                "id": "RSK-01",
                "description": "Complex authorization overrides could lead to configuration mismatches.",
                "mitigation": "Ensure individual access controls explicitly take precedence over role mappings, and write clear unit tests."
            }
        ],
        "assumptions": [
            {
                "id": "ASM-01",
                "description": "Assumes system has integration access to standard room categories and guest identity databases."
            }
        ],
        "questions_to_client": [
            {
                "id": "QST-01",
                "question": "How should refund conversions be calculated if the guest paid using loyalty program points?",
                "context": "Loyalty conversions need a defined standard cash equivalence policy."
            }
        ]
    }

def run_analysis(input_file):
    if not os.path.exists(input_file):
        logger.error(f"Input file {input_file} not found!")
        sys.exit(1)

    with open(input_file, "r") as f:
        req_text = f.read()

    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key or api_key.startswith("your_"):
        logger.warning("GEMINI_API_KEY is missing or template default. Using mock data.")
        return generate_mock_data()

    if not genai:
        logger.warning("google-generativeai package not loaded. Using mock data.")
        return generate_mock_data()

    logger.info("Executing requirements analysis via Gemini 2.5 Flash...")
    try:
        genai.configure(api_key=api_key)
        model = genai.GenerativeModel("gemini-2.5-flash")
        
        prompt_text = PROMPT_TEMPLATE.replace("{{REQUIREMENTS_TEXT}}", req_text)
        
        response = model.generate_content(
            prompt_text,
            generation_config={"response_mime_type": "application/json"}
        )
        
        raw_response = response.text.strip()
        json_match = re.search(r"({.*})", raw_response, re.DOTALL)
        if json_match:
            return json.loads(json_match.group(1))
        return json.loads(raw_response)
        
    except Exception as e:
        logger.error(f"Gemini API execution failed: {e}", exc_info=True)
        logger.info("Falling back to local mock analysis.")
        return generate_mock_data()

def send_email(html_content):
    sender = os.getenv("SMTP_SENDER_EMAIL")
    password = os.getenv("SMTP_SENDER_PASSWORD")
    recipient = os.getenv("SMTP_RECIPIENT_EMAIL")

    if not sender or not password or not recipient:
        logger.warning("Gmail SMTP configuration fields are incomplete in .env. Skipping transmission.")
        return False

    logger.info(f"Connecting to Gmail SMTP server to send report to {recipient}...")
    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = "TravelVentures: Client Requirements Analysis Report"
        msg["From"] = sender
        msg["To"] = recipient

        part1 = MIMEText("Please view in an HTML-compatible email client.", "plain")
        part2 = MIMEText(html_content, "html")
        msg.attach(part1)
        msg.attach(part2)

        server = smtplib.SMTP_SSL("smtp.gmail.com", 465)
        server.login(sender, password)
        server.sendmail(sender, recipient, msg.as_string())
        server.close()
        logger.info("Requirements report email transmitted successfully!")
        return True
    except Exception as e:
        logger.error(f"SMTP email delivery failed: {e}", exc_info=True)
        return False

def main():
    logger.info("=== Requirements Automation Agent Starting ===")
    
    input_file = "sample_requirements.txt"
    if len(sys.argv) > 1:
        input_file = sys.argv[1]

    data = run_analysis(input_file)

    with open("output_analysis.json", "w") as f:
        json.dump(data, f, indent=2)
    logger.info("Structured JSON output saved: output_analysis.json")

    logger.info("Compiling HTML email layout...")
    template_path = "email_template.html"
    if not os.path.exists(template_path):
        logger.error(f"Email template file {template_path} not found!")
        sys.exit(1)
    with open(template_path, "r") as f:
        HTML_TEMPLATE = f.read()

    try:
        from jinja2 import Template
        html_out = Template(HTML_TEMPLATE).render(**data)
    except Exception as e:
        logger.error(f"Jinja2 compiler error: {e}. Using raw text fallback.")
        html_out = HTML_TEMPLATE.replace("{{ functional_requirements }}", str(data))

    with open("output_preview.html", "w") as f:
        f.write(html_out)
    logger.info("HTML email preview saved: output_preview.html")

    send_email(html_out)
    logger.info("=== Requirements Automation Agent Complete ===")

if __name__ == "__main__":
    main()
