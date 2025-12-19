"""
FastAPI webhook endpoint for receiving Reform invoice data.

This service accepts webhook payloads from Reform, validates the data,
and logs the invoice information for processing.
"""

from fastapi import FastAPI, HTTPException, Request, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime
from contextlib import asynccontextmanager
import re
import ngrok
import json
import logging
import os
import traceback
from dotenv import load_dotenv
from pyairtable import Table

# Load environment variables from .env file
load_dotenv()

# Set up logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger(__name__)

# Configuration - loaded from .env file
NGROK_AUTHTOKEN = os.getenv("NGROK_AUTHTOKEN")
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET")
AIRTABLE_API_KEY = os.getenv("AIRTABLE_API_KEY")
AIRTABLE_BASE_ID = os.getenv("AIRTABLE_BASE_ID")
AIRTABLE_TABLE_NAME = os.getenv("AIRTABLE_TABLE_NAME", "Table 1")  # Default to "Table 1" if not set

if not NGROK_AUTHTOKEN:
    logger.warning("NGROK_AUTHTOKEN not set in environment variables")
if not WEBHOOK_SECRET:
    logger.warning("WEBHOOK_SECRET not set in environment variables")
if not AIRTABLE_API_KEY:
    logger.warning("AIRTABLE_API_KEY not set in environment variables")
if not AIRTABLE_BASE_ID:
    logger.warning("AIRTABLE_BASE_ID not set in environment variables")

# Initialize Airtable table connection
airtable_table = None
if AIRTABLE_API_KEY and AIRTABLE_BASE_ID:
    try:
        airtable_table = Table(AIRTABLE_API_KEY, AIRTABLE_BASE_ID, AIRTABLE_TABLE_NAME)
        logger.info(f"Airtable connection initialized for table: {AIRTABLE_TABLE_NAME}")
    except Exception as e:
        logger.error(f"Failed to initialize Airtable connection: {e}")
        airtable_table = None
else:
    logger.warning("Airtable credentials not configured - data will not be saved to Airtable")

@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Manage application lifespan events.
    Creates ngrok tunnel on startup and closes it on shutdown.
    """
    listener = None
    try:
        # Set the auth token
        ngrok.set_auth_token(NGROK_AUTHTOKEN)
        # Disconnect any existing tunnels first
        try:
            ngrok.disconnect()
        except Exception:
            # Ignore errors when disconnecting (may not exist)
            pass
        
        # Create a tunnel to localhost:3000
        # forward() returns a Task in async contexts, so we need to await it
        forward_result = ngrok.forward(3000)
        listener = await forward_result
        
        logger.info("=" * 60)
        logger.info("ngrok tunnel created!")
        logger.info(f"Public URL: {listener.url()}")
        logger.info(f"Forwarding to: http://localhost:3000")
        logger.info("=" * 60)
    except Exception as e:
        logger.warning(f"Failed to create ngrok tunnel: {e}")
        logger.debug(traceback.format_exc())
        logger.warning("You may need to set NGROK_AUTHTOKEN environment variable")
    
    yield
    
    # Shutdown: Close ngrok tunnel
    if listener:
        try:
            await listener.close()
            logger.info("ngrok tunnel closed")
        except Exception as e:
            logger.error(f"Error closing ngrok tunnel: {e}")

app = FastAPI(
    title="Reform Webhook Service",
    description="Webhook endpoint for receiving and processing Reform invoice data",
    version="1.0.0",
    lifespan=lifespan
)

# Security setup
security = HTTPBearer()


class WebhookResponse(BaseModel):
    """Response model for webhook endpoint."""
    ok: bool

class InvoiceData(BaseModel):
    """Invoice data model containing all invoice-related fields."""
    ct_number: str = Field(..., min_length=1, description="Container number")
    invoice_number: int = Field(..., description="Invoice number")
    invoice_date: str = Field(..., description="Invoice date in MM/DD/YYYY format")
    invoice_total: float = Field(..., description="Total invoice amount")
    filename: str = Field(..., description="Source filename")
    page_number: int = Field(..., ge=1, description="Page number (must be >= 1)")
    calculated_code: Optional[str] = Field(default="", description="Calculated code")
    MOT: Optional[str] = Field(default="", description="Mode of transport")
    Office: Optional[str] = Field(default="", description="Office location")
    Direction: Optional[str] = Field(default="", description="Import/Export direction")

    class Config:
        """Pydantic model configuration."""
        json_schema_extra = {
            "example": {
                "ct_number": "CT640399",
                "invoice_number": 5786786,
                "invoice_date": "01/07/2025",
                "invoice_total": 4700.0,
                "filename": "CT640399.pdf",
                "page_number": 1,
                "calculated_code": "",
                "MOT": "",
                "Office": "",
                "Direction": ""
            }
        }


class InvoiceWrapper(BaseModel):
    """Wrapper model for invoice data in webhook payload."""
    invoice_: InvoiceData


class ReformWebhookPayload(BaseModel):
    """Complete webhook payload structure from Reform."""
    result: InvoiceWrapper
    runId: Optional[str] = Field(default=None, description="Run identifier")
    success: Optional[bool] = Field(default=None, description="Success status")
    confidence: Optional[str] = Field(default=None, description="Confidence level")
    metadata: Optional[dict] = Field(default=None, description="Additional metadata")
    workflowId: Optional[str] = Field(default=None, description="Workflow identifier")

def validate_invoice_date(date_str: str) -> None:
    """
    Validate that the invoice date is in MM/DD/YYYY format.
    
    Args:
        date_str: Date string to validate
        
    Raises:
        ValueError: If date format is invalid or date is not parseable
    """
    if not re.match(r"^\d{2}/\d{2}/\d{4}$", date_str):
        raise ValueError("invoice_date must be in MM/DD/YYYY format")
    try:
        datetime.strptime(date_str, "%m/%d/%Y")
    except ValueError as e:
        raise ValueError(f"Invalid date: {date_str}. {str(e)}")


def save_to_airtable(invoice_data: InvoiceData, payload: ReformWebhookPayload) -> bool:
    """
    Save invoice data to Airtable.
    
    Args:
        invoice_data: The invoice data to save
        payload: The complete webhook payload
        
    Returns:
        True if successful, False otherwise
    """
    if not airtable_table:
        logger.warning("Airtable not configured - skipping save")
        return False
    
    try:
        # Map invoice data to Airtable fields
        # Note: Field names must match exactly what's in your Airtable table
        record_data = {
            "CT Number": invoice_data.ct_number,
            "Invoice Number": invoice_data.invoice_number,
            "Invoice Date": invoice_data.invoice_date,
            "Invoice Total": invoice_data.invoice_total,
            "Filename": invoice_data.filename,
            "Page Number": invoice_data.page_number,
            "Calculated Code": invoice_data.calculated_code or "",
            "MOT": invoice_data.MOT or "",
            "Office": invoice_data.Office or "",
            "Direction": invoice_data.Direction or "",
        }
        
        # Add optional metadata fields if they exist
        if payload.runId:
            record_data["Run ID"] = payload.runId
        if payload.workflowId:
            record_data["Workflow ID"] = payload.workflowId
        
        # Create record in Airtable
        airtable_table.create(record_data)
        logger.info(f"✅ Successfully saved invoice {invoice_data.ct_number} to Airtable")
        return True
        
    except Exception as e:
        logger.error(f"❌ Failed to save to Airtable: {str(e)}")
        logger.debug(traceback.format_exc())
        return False

@app.post(
    "/webhooks/reform",
    response_model=WebhookResponse,
    summary="Receive Reform webhook",
    description="Endpoint for receiving and processing webhook payloads from Reform",
    tags=["webhooks"]
)
async def reform_webhook(
    payload: ReformWebhookPayload,
    request: Request,
    credentials: HTTPAuthorizationCredentials = Depends(security),
) -> WebhookResponse:
    """
    Process incoming webhook from Reform.
    
    This endpoint:
    1. Validates Bearer token authentication
    2. Extracts and validates invoice data
    3. Logs all received information
    4. Saves data to Airtable (if configured)
    5. Returns success confirmation
    
    Args:
        payload: The webhook payload containing invoice data
        request: FastAPI request object
        credentials: Bearer token credentials for authentication
        
    Returns:
        WebhookResponse with ok=True if successful
        
    Raises:
        HTTPException: 401 if authentication fails, 400 if validation fails
    """
    # 1) Auth - Validate Bearer token
    if credentials.credentials != WEBHOOK_SECRET:
        logger.warning("Unauthorized webhook attempt")
        raise HTTPException(status_code=401, detail="Unauthorized")

    # 2) Extract invoice data from nested structure
    invoice_data = payload.result.invoice_

    # 3) Extra validation
    try:
        validate_invoice_date(invoice_data.invoice_date)
    except ValueError as e:
        logger.error(f"Validation error: {str(e)}")
        raise HTTPException(status_code=400, detail=str(e))

    # 4) Log and acknowledge quickly
    logger.info("=" * 80)
    logger.info("📥 RECEIVED REFORM WEBHOOK")
    logger.info("=" * 80)
    
    logger.info("📋 INVOICE DATA:")
    invoice_dict = invoice_data.model_dump()
    for key, value in invoice_dict.items():
        logger.info(f"   • {key}: {value}")
    
    logger.info("\n🔗 WEBHOOK METADATA:")
    logger.info(f"   • Run ID: {payload.runId}")
    logger.info(f"   • Success: {payload.success}")
    logger.info(f"   • Confidence: {payload.confidence}")
    logger.info(f"   • Workflow ID: {payload.workflowId}")
    
    if payload.metadata:
        logger.info(f"   • Metadata: {json.dumps(payload.metadata, indent=2)}")
    
    # 5) Save to Airtable
    logger.info("\n💾 SAVING TO AIRTABLE:")
    airtable_success = save_to_airtable(invoice_data, payload)
    if airtable_success:
        logger.info("   ✅ Data saved successfully")
    else:
        logger.warning("   ⚠️  Failed to save to Airtable (check logs above)")
    
    logger.info("=" * 80)
    logger.info("✅ Webhook processed successfully")
    logger.info("=" * 80 + "\n")
    
    return WebhookResponse(ok=True)
