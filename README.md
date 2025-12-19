# Reform Airtable Service

FastAPI webhook endpoint that receives invoice data from Reform, validates it, and automatically saves it to Airtable.

## Quick Start

### Prerequisites
- Python 3.8+
- Airtable account with Personal Access Token
- ngrok account (for public webhook URL)

### Setup

1. **Clone and install dependencies:**
   ```bash
   python3 -m venv venv
   source venv/bin/activate  # On Windows: venv\Scripts\activate
   pip install -r requirements.txt
   ```

2. **Configure environment variables:**
   Create a `.env` file in the project root:
   ```env
   NGROK_AUTHTOKEN=your_ngrok_token
   WEBHOOK_SECRET=your_webhook_secret
   AIRTABLE_API_KEY=pat_your_airtable_token
   AIRTABLE_BASE_ID=appYourBaseId
   AIRTABLE_TABLE_NAME=Accounts Payable
   ```

3. **Set up Airtable:**
   - Create a table with columns: `CT Number`, `Invoice Number`, `Invoice Date`, `Invoice Total`, `Filename`, `Page Number`, `Calculated Code`, `MOT`, `Office`, `Direction`, `Run ID`, `Workflow ID`
   - Import `airtable_sample_data.csv` to verify structure

4. **Start the server:**
   ```bash
   python -m uvicorn main:app --host 0.0.0.0 --port 3000 --reload
   ```

5. **Configure Reform webhook:**
   - URL: `https://your-ngrok-url.ngrok-free.dev/webhooks/reform`
   - Method: POST
   - Authentication: Bearer Token (use `WEBHOOK_SECRET` from `.env`)

### Testing

Send a POST request to test:
```bash
curl -X POST http://localhost:3000/webhooks/reform \
  -H "Authorization: Bearer your_webhook_secret" \
  -H "Content-Type: application/json" \
  -d '{
    "result": {
      "invoice_": {
        "ct_number": "CT640399",
        "invoice_number": 5786786,
        "invoice_date": "01/07/2025",
        "invoice_total": 4700,
        "filename": "CT640399.pdf",
        "page_number": 1
      }
    },
    "runId": "test123",
    "success": true,
    "workflowId": "workflow123"
  }'
```

## Automation Overview

This automation ingests inbound emails with invoice attachments, extracts and enriches shipment data, validates critical identifiers, and posts a normalized record to Airtable via a hosted endpoint. The system is designed to be resilient to partial redactions and missing fields while still surfacing errors through explicit exceptions rather than hard failures.

## How to Run It

The automation is triggered by sending an email to a designated ingestion address. You can also rerun prior deployments. 

Steps
- Send an email to the target inbox with any subject and body content.

- Attach a PDF invoice to the email.

- The automation automatically processes the email upon receipt.

- To test edge cases, send multiple emails with variations such as:
  - Redacted CT number in the attachment
  - CT number present only in the subject
  - CT number present only in the body
  - Missing enrichment fields in the reference spreadsheet

- After making changes to the automation, redeploy and resend test emails to validate updates.

In practice, four to five test emails cover most edge cases and validate end to end behavior.

## Design Overview

The automation follows a linear pipeline with guarded validation and enrichment steps.

High level flow
- Email ingestion

- Attachment extraction

- Subject extraction

- Body extraction

- CT number normalization and validation

- Shipment enrichment

- Data transformation 

- POST to hosted endpoint for Airtable ingestion

### Key design details

Attachment extraction is attempted first using a structured extraction shape tailored to invoice PDFs.

Subject and body extraction act as fallback sources for the CT number in case the attachment is redacted.

Ideally, conditional branching would short circuit once a CT number is found. Due to tooling limitations, all extraction paths currently run sequentially.

The CT number is normalized by stripping spaces and special characters to ensure consistent matching.

If no CT number is found, an exception is raised but the workflow continues so failures are observable without stopping downstream processing.

Shipment enrichment is performed by matching the CT number against a spreadsheet reference to retrieve movement direction and related metadata - MOT, office, and direction.

Missing enrichment fields raise exceptions for visibility.

Final transformation ensures correct Airtable types and generates a derived shipment code based on enriched attributes.

Data is sent via a POST request to a hosted endpoint that writes into Airtable.

The overall structure prioritizes debuggability and resilience over strict early termination.


## Assumptions

- Input attachments are PDFs.

- Invoices generally contain a CT number in at least one of three locations: attachment, subject, or body.

- The reference spreadsheet is the source of truth for shipment enrichment data.

- Airtable schema matches the transformed payload structure.

- Exceptions are acceptable as signals for data quality issues and do not need to block ingestion entirely.


## Improvements

With additional time, I would focus on the following enhancements:

- Implement true conditional branching so fallback extraction only runs when needed.

- Fixed bugs with not being able to enrich the data 

- Add support for non PDF attachment types.

- Add structured logging and metrics around extraction success rates.

- Introduce schema validation against Airtable prior to POST requests.


## BUGS

- Variables page - not responsive with the screen size 

- On the Automation page - the Extract node, when multi input types selected, the shapes dropdown gets cut off 
￼
- Nothing was enriching - not sure if on my end or something else 

- Cannot remove a conditional node in the middle of the workflow 

- Copying the object response also copies the item count 
￼