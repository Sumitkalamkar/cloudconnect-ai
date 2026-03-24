import json
import boto3
import base64
import os
import logging
from datetime import datetime



logger = logging.getLogger()
logger.setLevel(logging.INFO)

def log(level, event, **kwargs):
    entry = {
        "timestamp": datetime.utcnow().isoformat() + "Z",
        "level":     level,
        "event":     event,
        **kwargs,
    }
    if level == "ERROR":
        logger.error(json.dumps(entry))
    elif level == "WARN":
        logger.warning(json.dumps(entry))
    else:
        logger.info(json.dumps(entry))


# ── Config ─────────────────────────────────────────────────
REGION         = os.environ.get("AWS_REGION", "ap-south-1")
SNS_TOPIC_ARN  = os.environ.get("SNS_TOPIC_ARN", "")
ALLOWED_ORIGIN = os.environ.get("ALLOWED_ORIGIN", "*")
SES_SENDER     = os.environ.get("SES_SENDER", "sumitaws1418@gmail.com")

BEDROCK_MODEL_ID = "us.amazon.nova-micro-v1:0"

MAX_NAME_LEN    = 100
MAX_EMAIL_LEN   = 254
MAX_SUBJECT_LEN = 200
MAX_MSG_LEN     = 2000
MAX_IMAGE_B64   = 6_000_000

sns_client      = boto3.client("sns",             region_name=REGION)
rekognition     = boto3.client("rekognition",     region_name=REGION)
bedrock_runtime = boto3.client("bedrock-runtime", region_name="us-east-1")
ses_client      = boto3.client("ses",             region_name="ap-south-1")

def cors_headers():
    return {
        "Access-Control-Allow-Origin":  ALLOWED_ORIGIN,
        "Access-Control-Allow-Headers": "Content-Type,X-Api-Key",
        "Access-Control-Allow-Methods": "OPTIONS,POST",
        "Content-Type":                 "application/json",
    }


# ── Main Handler ───────────────────────────────────────────
def lambda_handler(event, context):
    request_id = context.aws_request_id if context else "local"

    log("INFO", "request_received",
        request_id=request_id,
        http_method=event.get("httpMethod"),
    )

    if event.get("httpMethod") == "OPTIONS":
        return {"statusCode": 200, "headers": cors_headers(), "body": ""}

    # ── Parse body ─────────────────────────────────────────
    try:
        raw_body = event.get("body", "{}")
        data = json.loads(raw_body) if isinstance(raw_body, str) else (raw_body or {})
    except json.JSONDecodeError as e:
        log("WARN", "invalid_json", request_id=request_id, error=str(e))
        return error_response(400, "Invalid JSON in request body")

    # ── Validate inputs ────────────────────────────────────
    name      = sanitize(data.get("name", ""),    MAX_NAME_LEN)
    email     = sanitize(data.get("email", ""),   MAX_EMAIL_LEN)
    subject   = sanitize(data.get("subject", ""), MAX_SUBJECT_LEN)
    message   = sanitize(data.get("message", ""), MAX_MSG_LEN)
    image_b64 = data.get("image")

    missing = [f for f, v in [("name", name), ("email", email),
                               ("subject", subject), ("message", message)] if not v]
    if missing:
        log("WARN", "validation_failed", request_id=request_id, missing_fields=missing)
        return error_response(400, f"Missing or empty fields: {', '.join(missing)}")

    if not is_valid_email(email):
        return error_response(400, "Invalid email address format")

    if image_b64 and len(image_b64) > MAX_IMAGE_B64:
        return error_response(400, "Image too large. Maximum size is 4.5MB")

    ts = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S UTC")

    # ── Step 1: Rekognition ────────────────────────────────
    rekognition_labels  = []
    rekognition_summary = "No image provided."

    if image_b64:
        t0 = now_ms()
        try:
            rek_resp = rekognition.detect_labels(
                Image={"Bytes": base64.b64decode(image_b64)},
                MaxLabels=8,
                MinConfidence=70.0,
            )
            rekognition_labels = [
                {"name": l["Name"], "confidence": round(l["Confidence"], 1)}
                for l in rek_resp.get("Labels", [])
            ]
            names = [l["name"] for l in rekognition_labels]
            rekognition_summary = (
                f"Detected {len(names)} objects: {', '.join(names)}"
                if names else "No labels detected."
            )
            log("INFO", "rekognition_success",
                request_id=request_id,
                labels_detected=len(names),
                duration_ms=now_ms() - t0,
            )
        except Exception as e:
            rekognition_summary = "Image analysis failed."
            log("ERROR", "rekognition_failed",
                request_id=request_id, error=str(e), duration_ms=now_ms() - t0)

    # ── Step 2: Bedrock ────────────────────────────────────
    ai_reply = f"Thank you, {name}! We received your message about '{subject}' and will respond shortly. — The CloudConnect Team"

    t0 = now_ms()
    try:
        prompt = build_bedrock_prompt(name, subject, message,
                                      rekognition_summary if image_b64 else None)
        bedrock_body = json.dumps({
            "messages": [{"role": "user", "content": [{"text": prompt}]}],
            "inferenceConfig": {"max_new_tokens": 200},
        })
        resp    = bedrock_runtime.invoke_model(
            modelId=BEDROCK_MODEL_ID,
            contentType="application/json",
            accept="application/json",
            body=bedrock_body,
        )
        result  = json.loads(resp["body"].read())
        ai_reply = result["output"]["message"]["content"][0]["text"].strip()
        log("INFO", "bedrock_success",
            request_id=request_id,
            reply_length=len(ai_reply),
            duration_ms=now_ms() - t0,
        )
    except Exception as e:
        log("ERROR", "bedrock_failed",
            request_id=request_id, error=str(e), duration_ms=now_ms() - t0)

    # ── Step 3: SNS — notify owner ─────────────────────────
    sns_message_id = None
    t0 = now_ms()
    try:
        label_str = "\n".join(
            [f"  • {l['name']} ({l['confidence']}%)" for l in rekognition_labels]
        ) or "  (no image provided)"

        sns_body = f"""
CloudConnect AI — Contact Form Submission
{'=' * 52}
  From    : {name}
  Email   : {email}
  Subject : {subject}
  Time    : {ts}
  Req ID  : {request_id}

{'─' * 52}
MESSAGE:
{message}

{'─' * 52}
REKOGNITION — IMAGE ANALYSIS:
{label_str}

{'─' * 52}
BEDROCK AI REPLY (sent to user via SES):
{ai_reply}

{'=' * 52}
AWS Lambda · Rekognition · Bedrock · SNS · SES
        """.strip()

        pub = sns_client.publish(
            TopicArn=SNS_TOPIC_ARN,
            Subject=f"[CloudConnect AI] {subject}",
            Message=sns_body,
        )
        sns_message_id = pub.get("MessageId")
        log("INFO", "sns_published",
            request_id=request_id,
            sns_message_id=sns_message_id,
            duration_ms=now_ms() - t0,
        )
    except Exception as e:
        log("ERROR", "sns_failed",
            request_id=request_id, error=str(e), duration_ms=now_ms() - t0)

    # ── Step 4: SES — send confirmation to user ────────────
    ses_sent = False
    t0 = now_ms()
    try:
        label_text = ""
        if rekognition_labels:
            top3 = ", ".join([l["name"] for l in rekognition_labels[:3]])
            label_text = f"\nImage Analysis: We detected {top3} in your photo.\n"

        ses_body = f"""Dear {name},

Thank you for contacting us!

We received your message about "{subject}" and our AI has generated a response for you:

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{ai_reply}
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{label_text}
Submitted: {ts}
Reference: {request_id}

Best regards,
The CloudConnect Team

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Powered by AWS Lambda · Rekognition · Bedrock · SES
        """.strip()

        ses_client.send_email(
            Source=SES_SENDER,
            Destination={"ToAddresses": [email]},
            Message={
                "Subject": {"Data": f"Re: {subject} — CloudConnect AI"},
                "Body":    {"Text": {"Data": ses_body}},
            }
        )
        ses_sent = True
        log("INFO", "ses_sent",
            request_id=request_id,
            recipient=email,
            duration_ms=now_ms() - t0,
        )
    except Exception as e:
        log("ERROR", "ses_failed",
            request_id=request_id, error=str(e), duration_ms=now_ms() - t0)

    log("INFO", "request_completed",
        request_id=request_id,
        sender_email=email,
        had_image=bool(image_b64),
        rekognition_labels=len(rekognition_labels),
        ses_sent=ses_sent,
    )

    return {
        "statusCode": 200,
        "headers":    cors_headers(),
        "body":       json.dumps({
            "success":           True,
            "aiReply":           ai_reply,
            "rekognitionLabels": rekognition_labels,
            "snsMessageId":      sns_message_id,
            "emailSent":         ses_sent,
            "requestId":         request_id,
        }),
    }


# ── Helpers ────────────────────────────────────────────────
def sanitize(value: str, max_len: int) -> str:
    return str(value).strip()[:max_len]

def is_valid_email(email: str) -> bool:
    import re
    return bool(re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email))

def now_ms() -> int:
    import time
    return int(time.time() * 1000)

def build_bedrock_prompt(name, subject, message, image_context=None):
    img_line = f"\n- Image Analysis: {image_context}" if image_context else ""
    return f"""You are a professional assistant responding to a contact form.

Contact:
- Name: {name}
- Subject: {subject}
- Message: {message}{img_line}

Write a warm, concise reply (3-4 sentences). Address by first name.
Reference their subject naturally. Sign off as "The CloudConnect Team".
Do not use placeholders."""

def error_response(status_code, message):
    return {
        "statusCode": status_code,
        "headers":    cors_headers(),
        "body":       json.dumps({"error": message}),
    }