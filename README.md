# CloudConnect AI

> A production-grade serverless contact form powered by AWS AI services — built for portfolio & CV demonstration.

![AWS](https://img.shields.io/badge/AWS-Serverless-FF9900?style=for-the-badge&logo=amazonaws&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=for-the-badge&logo=python&logoColor=white)
![Status](https://img.shields.io/badge/Status-Live-00e5b0?style=for-the-badge)
![License](https://img.shields.io/badge/License-MIT-blue?style=for-the-badge)

---

## Live Demo

**[https://d1y0391zwi9x8t.cloudfront.net](https://d1y0391zwi9x8t.cloudfront.net)**

> Fill the form, upload a photo — watch AI analyse it in real time!

---

| Contact Form | AI Results |
|-------------|-----------|
| <img src="image/form.png" width="300"> | <img src="image/AI.png" width="300"> |

---

## Architecture

```
Browser
   ↓  HTTPS
CloudFront CDN  (Global edge, HTTPS only)
   ↓  serves
Private S3 Bucket  (index.html + style.css)
   ↓  fetch() POST
API Gateway  (Rate limited: 10 req/s · 1000 req/day · Resource Policy)
   ↓  triggers
Lambda Function  (Python 3.12 · 30s timeout · Structured logging)
   ├──→ Amazon Rekognition  →  Detect labels in uploaded image
   ├──→ Amazon Bedrock      →  Generate personalised AI reply (Nova Micro)
   ├──→ Amazon SNS          →  Notify owner via email
   └──→ Amazon SES          →  Send confirmation to user
              ↓
   CloudWatch Alarms  (Error rate + Duration monitoring)
```

---

## Features

- **Image Analysis** — Upload any photo, Amazon Rekognition detects objects with confidence scores
- **AI Reply Generation** — Amazon Bedrock (Nova Micro) writes a personalised response
- **Dual Email Notifications** — SNS alerts the owner, SES sends confirmation to the user
- **Secured API** — API Gateway resource policy restricts calls to CloudFront origin only
- **Rate Limited** — 10 req/s, 1000 req/day prevents abuse
- **Structured Logging** — JSON logs in CloudWatch with Log Insights queries
- **Error Alerting** — CloudWatch alarm triggers if Lambda errors exceed threshold
- **Global CDN** — CloudFront serves content from edge locations worldwide

---

## 🛠️ Tech Stack

| Service | Purpose |
|---|---|
| **Amazon S3** | Private static website hosting |
| **Amazon CloudFront** | HTTPS CDN with Origin Access Control |
| **Amazon API Gateway** | REST API with rate limiting & resource policy |
| **AWS Lambda** | Python serverless backend |
| **Amazon Rekognition** | AI image label detection |
| **Amazon Bedrock** | Generative AI reply (Amazon Nova Micro) |
| **Amazon SNS** | Owner email notifications |
| **Amazon SES** | User confirmation emails |
| **Amazon CloudWatch** | Structured logging + error alarms |
| **AWS IAM** | Least-privilege role-based access |

---

## Project Structure

```
cloudconnect-ai/
├── s3-frontend/
│   ├── index.html          # Frontend UI with image upload
│   └── style.css           # Dark theme styling
├── lambda/
│   └── lambda_function.py  # Main Lambda handler
└── README.md
```

---

## Setup Guide

### Prerequisites
- AWS Account (Free tier works)
- Basic AWS console knowledge

---

### Phase 1 — SNS (Email Notifications)

1. Go to **SNS → Topics → Create topic**
   - Type: `Standard`
   - Name: `cloudconnect-notifications`

2. Create subscription:
   - Protocol: `Email`
   - Endpoint: `your@email.com`

3. **Confirm the subscription** from your inbox 

---

### Phase 2 — IAM Role

1. **IAM → Roles → Create role**
   - Trusted entity: `AWS service → Lambda`

2. Attach these policies:
   - `AWSLambdaBasicExecutionRole`
   - `AmazonSNSFullAccess`
   - `AmazonRekognitionReadOnlyAccess`
   - `AmazonBedrockFullAccess`
   - `AmazonSESFullAccess`

3. Role name: `cloudconnect-ai-lambda-role`

---

### Phase 3 — SES (User Emails)

1. **SES → Verified identities → Create identity**
   - Type: `Email address`
   - Enter your email → verify from inbox

> SES starts in Sandbox mode — can only send to verified emails.
> Request production access to send to anyone.

---

### Phase 4 — Lambda Function

1. **Lambda → Create function**
   - Name: `cloudconnect-ai-handler`
   - Runtime: `Python 3.12`
   - Role: `cloudconnect-ai-lambda-role`

2. Paste code from `lambda/lambda_function.py` → **Deploy**

3. Configuration → General:
   - Timeout: `30 seconds`
   - Memory: `256 MB`

4. Configuration → Environment variables:

   | Key | Value |
   |---|---|
   | `SNS_TOPIC_ARN` | `arn:aws:sns:ap-south-1:XXXX:cloudconnect-notifications` |
   | `ALLOWED_ORIGIN` | `https://XXXX.cloudfront.net` |
   | `SES_SENDER` | `your@email.com` |

---

### Phase 5 — API Gateway

1. **API Gateway → Create API → REST API**
   - Name: `cloudconnect-ai-api`
   - Type: `Regional`

2. Create resource `/contact` → Enable CORS

3. Create `POST` method → Integration: `Lambda → cloudconnect-ai-handler`

4. Enable Lambda Proxy Integration 

5. Resource Policy:
```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Principal": "*",
    "Action": "execute-api:Invoke",
    "Resource": "arn:aws:execute-api:ap-south-1:*:YOUR_API_ID/prod/*/*"
  }]
}
```

6. **Deploy API** → Stage: `prod`
7. Copy **Invoke URL**

---

### Phase 6 — Update Frontend

In `s3-frontend/index.html` update:

```javascript
const API_URL = "https://YOUR_API_ID.execute-api.ap-south-1.amazonaws.com/prod/contact";
```

---

### Phase 7 — S3 Bucket

1. **S3 → Create bucket**
   - Name: `cloudconnect-ai-website`
   - Keep "Block all public access"  (CloudFront handles access)

2. Upload `index.html` and `style.css`

3. Enable **Static Website Hosting** → Index: `index.html`

---

### Phase 8 — CloudFront

1. **CloudFront → Create distribution**
   - Origin: your S3 bucket
   - Origin access: `Origin Access Control (OAC)` → Create new OAC
   - Viewer protocol: `Redirect HTTP to HTTPS`
   - Default root object: `index.html`
   - WAF: `Do not enable` (avoid charges)

2. Copy the **bucket policy** from the yellow banner → paste in S3 bucket policy

3. Wait ~10 minutes for deployment

4. Update Lambda `ALLOWED_ORIGIN` to: `https://XXXX.cloudfront.net`

---

### Phase 9 — CloudWatch Alarm

1. **CloudWatch → Alarms → Create alarm**
2. Metric: `Lambda → cloudconnect-ai-handler → Errors`
3. Condition: Sum > 5 in 5 minutes
4. Action: Notify `cloudconnect-notifications` SNS topic
5. Name: `cloudconnect-lambda-errors`

---

### Phase 10 — Test

Open your CloudFront URL → fill form → upload a photo → submit!

Expected results:
- Rekognition label chips appear
- Bedrock AI reply displayed
- SNS email received (owner)
- SES email received (user)

---

## CloudWatch Log Insights Queries

**View all errors:**
```
fields @timestamp, event, error
| filter level = "ERROR"
| sort @timestamp desc
| limit 20
```

**Average Bedrock response time:**
```
fields duration_ms
| filter event = "bedrock_success"
| stats avg(duration_ms) as avg_ms
```

**Requests per user:**
```
fields sender_email
| filter event = "request_completed"
| stats count() by sender_email
```

---

## Cost Estimate

| Service | Free Tier | Estimated Cost |
|---|---|---|
| S3 | 5GB / 20k requests | ₹0 |
| CloudFront | 1TB / 10M requests | ₹0 |
| API Gateway | 1M calls/month | ₹0 |
| Lambda | 1M invocations | ₹0 |
| Rekognition | 5000 images/month | ₹0 |
| SNS | 1000 emails/month | ₹0 |
| SES | 62,000 emails/month | ₹0 |
| Bedrock | Pay per token | ~₹2-5/month |
| **Total** | | **< ₹5/month** |

---

## Security

- Private S3 bucket — no public access
- CloudFront Origin Access Control
- API Gateway resource policy — CloudFront origin only
- Rate limiting — 10 req/s, 1000 req/day
- Input validation & sanitization in Lambda
- IAM least-privilege roles
- Environment variables for all secrets

---

## 🧹 Cleanup

To avoid AWS charges, delete in this order:

```
1. CloudFront → disable → delete
2. S3 → empty bucket → delete
3. API Gateway → delete API
4. Lambda → delete function
5. SNS → delete subscriptions → delete topic
6. SES → delete verified identity
7. IAM → delete role
8. CloudWatch → delete alarms
```

---

## CV Description

> Built a production-grade serverless AI application on AWS integrating:
> **S3** (private hosting) · **CloudFront** (HTTPS CDN) · **API Gateway** (rate limiting, resource policy) · **Lambda** (Python, structured logging) · **Rekognition** (image analysis) · **Bedrock/Nova** (generative AI) · **SNS** (owner notifications) · **SES** (user emails) · **CloudWatch** (monitoring & alarms)

---

## Author

**Sumit Kalamkar**

[![LinkedIn](https://img.shields.io/badge/LinkedIn-Connect-0077B5?style=for-the-badge&logo=linkedin)](https://linkedin.com/in/your-profile)
[![GitHub](https://img.shields.io/badge/GitHub-Follow-181717?style=for-the-badge&logo=github)](https://github.com/your-username)

---

## License

MIT License — feel free to use this project for learning!
