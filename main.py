import io
import os
import re
import logging
from typing import List, Optional
from fastapi import FastAPI, HTTPException, UploadFile, File, Query, Depends, status
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager

from config import FASTAPI_HOST, FASTAPI_PORT, ADMIN_USERNAME, ADMIN_PASSWORD
from database import init_db
from models import (
    ProductResponse, ProductCreate, CategorySummary,
    AdminLoginRequest, AdminLoginResponse, ExcelUploadResponse,
    OrderCreate, OrderResponse, OrderCancelRequest, OrderStatusUpdateRequest,
    SupportNotifyRequest, SupportNotifyResponse
)
from excel_service import parse_stock_excel
import repository as repo
from slack_service import send_support_message, notify_order_placed, notify_order_cancelled

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger("akki_backend")

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Initialize database tables
    logger.info("Initializing database schema...")
    try:
        init_db()
        logger.info("Database schema verified.")
        
        # Check if products already exist, if not, auto-seed from data/stock_entry.xlsx
        stats = repo.get_stats()
        if stats["total_products"] == 0:
            stock_path = os.path.join(os.path.dirname(__file__), "data", "stock_entry.xlsx")
            if os.path.exists(stock_path):
                logger.info(f"Auto-seeding initial inventory from {stock_path}...")
                products = parse_stock_excel(stock_path)
                ins, upd = repo.bulk_upsert_products(products, sync_mode=True)
                logger.info(f"Auto-seed completed: {ins} inserted, {upd} updated.")
    except Exception as e:
        logger.error(f"Error during startup initialization: {e}")
    yield
    logger.info("Shutting down backend...")

app = FastAPI(
    title="AKKI LATEST COLLECTIONS - Backend API",
    description="FastAPI Backend for Akki Latest Collections E-Commerce Application",
    version="1.0.0",
    lifespan=lifespan
)

# Enable CORS for Streamlit and external clients
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/", tags=["General"])
def root():
    return {
        "app": "AKKI LATEST COLLECTIONS API",
        "status": "Online",
        "documentation": "/docs",
        "endpoints": {
            "products": "/api/products",
            "categories": "/api/categories",
            "subcategories": "/api/subcategories",
            "stats": "/api/stats",
            "upload_excel": "/api/admin/upload-excel"
        }
    }

@app.get("/api/health", tags=["General"])
def health_check():
    stats = repo.get_stats()
    return {"status": "ok", "stats": stats}

@app.get("/api/stats", tags=["Products"])
def get_dashboard_stats():
    return repo.get_stats()

@app.get("/api/categories", response_model=List[CategorySummary], tags=["Categories"])
def get_categories():
    """Retrieve all categories, product counts, and subcategories."""
    return repo.get_categories_summary()

@app.get("/api/subcategories", response_model=List[str], tags=["Categories"])
def get_subcategories(category: Optional[str] = Query(None, description="Category name to filter subcategories")):
    """Retrieve subcategories for a given category (or all if category is omitted)."""
    return repo.get_subcategories(category=category)

@app.get("/api/products", response_model=List[ProductResponse], tags=["Products"])
def get_products(
    category: Optional[str] = Query(None, description="Filter by category"),
    subcategory: Optional[str] = Query(None, description="Filter by subcategory"),
    search: Optional[str] = Query(None, description="Search keyword in title, category or description"),
    min_price: Optional[float] = Query(None, description="Minimum price filter"),
    max_price: Optional[float] = Query(None, description="Maximum price filter"),
    sort_by: Optional[str] = Query(None, description="Sort order: price_asc, price_desc, rating_desc, discount_desc, newest"),
    limit: int = Query(200, ge=1, le=1000),
    offset: int = Query(0, ge=0)
):
    """Retrieve product listings with filters and sorting."""
    return repo.get_products(
        category=category,
        subcategory=subcategory,
        search=search,
        min_price=min_price,
        max_price=max_price,
        sort_by=sort_by,
        limit=limit,
        offset=offset
    )

@app.get("/api/products/{product_id}", response_model=ProductResponse, tags=["Products"])
def get_product_detail(product_id: int):
    """Retrieve full details of a specific product by ID."""
    product = repo.get_product_by_id(product_id)
    if not product:
        raise HTTPException(status_code=404, detail=f"Product with ID {product_id} not found.")
    return product

@app.delete("/api/products/{product_id}", tags=["Products"])
def delete_product(product_id: int):
    """Delete a specific product by ID."""
    success = repo.delete_product(product_id)
    if not success:
        raise HTTPException(status_code=404, detail="Product not found.")
    return {"message": "Product successfully deleted.", "id": product_id}

@app.post("/api/admin/login", response_model=AdminLoginResponse, tags=["Admin"])
def admin_login(creds: AdminLoginRequest):
    """Authenticate administrator to access the admin dashboard."""
    if creds.username == ADMIN_USERNAME and creds.password == ADMIN_PASSWORD:
        return AdminLoginResponse(
            authenticated=True,
            message="Admin authentication successful.",
            token="akki-admin-secure-session-token"
        )
    return AdminLoginResponse(
        authenticated=False,
        message="Invalid admin username or password.",
        token=None
    )

@app.post("/api/admin/upload-excel", response_model=ExcelUploadResponse, tags=["Admin"])
async def upload_stock_excel(file: UploadFile = File(...)):
    """
    Upload and parse stock_entry.xlsx to automatically update the MySQL database inventory.
    """
    if not file.filename.endswith((".xlsx", ".xls")):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid file format. Please upload an Excel (.xlsx or .xls) file."
        )

    try:
        contents = await file.read()
        file_buffer = io.BytesIO(contents)
        products = parse_stock_excel(file_buffer)
        
        if not products:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No valid product rows could be extracted from the file."
            )

        inserted, updated = repo.bulk_upsert_products(products, sync_mode=True)

        # Also backup/save uploaded file to data/stock_entry.xlsx
        data_dir = os.path.join(os.path.dirname(__file__), "data")
        os.makedirs(data_dir, exist_ok=True)
        backup_path = os.path.join(data_dir, "stock_entry.xlsx")
        with open(backup_path, "wb") as f:
            f.write(contents)

        return ExcelUploadResponse(
            success=True,
            message=f"Stock data updated successfully: {inserted} products loaded from uploaded file.",
            inserted_count=inserted,
            updated_count=updated,
            total_records=len(products)
        )
    except Exception as e:
        logger.error(f"Error processing Excel upload: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to process Excel file: {str(e)}"
        )

# ==============================================================================
# ORDER MANAGEMENT ENDPOINTS
# ==============================================================================

@app.post("/api/orders", response_model=OrderResponse, status_code=status.HTTP_201_CREATED, tags=["Orders"])
def place_order(order_req: OrderCreate):
    """Place a new customer order."""
    try:
        order = repo.create_order(order_req.model_dump())
        try:
            notify_order_placed(order)
        except Exception as slack_err:
            logger.warning(f"Slack order-placed notification failed: {slack_err}")
        return order
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ve))
    except Exception as e:
        logger.error(f"Error placing order: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Failed to place order: {str(e)}")


@app.get("/api/orders", response_model=List[OrderResponse], tags=["Orders"])
def get_orders(
    customer_name: Optional[str] = Query(None, description="Filter by customer name"),
    phone: Optional[str] = Query(None, description="Filter by phone number"),
    status_filter: Optional[str] = Query(None, alias="status", description="Filter by order status"),
    limit: int = Query(50, ge=1, le=200)
):
    """Retrieve the list of customer orders."""
    return repo.list_orders(customer_name=customer_name, phone=phone, status=status_filter, limit=limit)


@app.get("/api/orders/{oid}", response_model=OrderResponse, tags=["Orders"])
def track_order(oid: str):
    """Track and retrieve full order details by Order Code (e.g., ORD-1001) or numeric ID."""
    order = repo.get_order_by_identifier(oid)
    if not order:
        raise HTTPException(status_code=404, detail=f"Order '{oid}' not found.")
    return order


@app.post("/api/orders/{oid}/cancel", tags=["Orders"])
def cancel_order(oid: str, req: Optional[OrderCancelRequest] = None):
    """Cancel an order by Order Code or numeric ID."""
    reason = req.reason if req and req.reason else "Cancelled by customer"
    success, message, order = repo.cancel_order(oid, reason=reason)
    if not order:
        raise HTTPException(status_code=404, detail=message)
    if not success:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=message)
    try:
        notify_order_cancelled(order, reason=reason)
    except Exception as slack_err:
        logger.warning(f"Slack order-cancelled notification failed: {slack_err}")
    return {"success": True, "message": message, "order": order}


@app.patch("/api/orders/{oid}/status", tags=["Orders"])
def update_order_status(oid: str, req: OrderStatusUpdateRequest):
    """Update order tracking status (e.g. Order Placed, Confirmed, Packed, Shipped, Out for Delivery, Delivered)."""
    success, message, order = repo.update_order_status(oid, req.status)
    if not order and "not found" in message.lower():
        raise HTTPException(status_code=404, detail=message)
    if not success:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=message)
    return {"success": True, "message": message, "order": order}


# ==============================================================================
# SLACK SUPPORT NOTIFICATION ENDPOINT
# ==============================================================================

@app.post("/api/support/notify", response_model=SupportNotifyResponse, tags=["Support"])
def notify_support_team(req: SupportNotifyRequest):
    """Send a customer support escalation/request message to the #support-team Slack channel."""
    resolved_order_id = (req.order_id or "").strip()
    if not resolved_order_id and req.issue_summary:
        match = re.search(r"\bORD-\d+\b", req.issue_summary, re.IGNORECASE)
        if match:
            resolved_order_id = match.group(0).upper()

    resolved_name = (req.customer_name or "").strip()
    resolved_contact = (req.customer_contact or "").strip()

    needs_name = not resolved_name or resolved_name.lower() in ("customer", "unknown", "n/a", "not provided")
    needs_contact = not resolved_contact or resolved_contact.lower() in ("not provided", "n/a", "none", "unknown")

    if resolved_order_id and (needs_name or needs_contact):
        try:
            order = repo.get_order_by_identifier(resolved_order_id)
            if order:
                resolved_order_id = order.get("order_code") or resolved_order_id
                if needs_name and order.get("customer_name"):
                    resolved_name = str(order["customer_name"]).strip()
                if needs_contact and order.get("phone"):
                    resolved_contact = str(order["phone"]).strip()
        except Exception as e:
            logger.warning(f"Could not enrich support notification from order '{resolved_order_id}': {e}")

    res = send_support_message(
        issue_summary=req.issue_summary,
        customer_name=resolved_name or "Customer",
        customer_contact=resolved_contact,
        order_id=resolved_order_id,
        category=req.category or "General Support",
        priority=req.priority or "Medium",
        source=req.source or "Ask Akki AI Agent",
    )
    if res.get("success"):
        return SupportNotifyResponse(
            success=True,
            message="Support team notified on Slack.",
            channel=res.get("channel"),
            ts=res.get("ts"),
        )
    return SupportNotifyResponse(
        success=False,
        message=res.get("error", "Failed to notify support team on Slack."),
        skipped=bool(res.get("skipped", False)),
    )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host=FASTAPI_HOST, port=FASTAPI_PORT, reload=True)
