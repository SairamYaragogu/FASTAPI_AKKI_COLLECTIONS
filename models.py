from typing import List, Optional
from pydantic import BaseModel, Field

class ProductBase(BaseModel):
    sno: Optional[int] = None
    category: str
    subcategory: str
    title: str
    description: Optional[str] = None
    price: float
    mrp: Optional[float] = None
    discount_pct: Optional[int] = None
    rating: Optional[float] = 4.3
    reviews_count: Optional[int] = 120
    image_urls: List[str] = Field(default_factory=list)
    primary_image: Optional[str] = None
    stock_status: Optional[str] = "In Stock"

class ProductCreate(ProductBase):
    pass

class ProductUpdate(BaseModel):
    sno: Optional[int] = None
    category: Optional[str] = None
    subcategory: Optional[str] = None
    title: Optional[str] = None
    description: Optional[str] = None
    price: Optional[float] = None
    mrp: Optional[float] = None
    discount_pct: Optional[int] = None
    image_urls: Optional[List[str]] = None
    primary_image: Optional[str] = None
    stock_status: Optional[str] = None

class ProductResponse(ProductBase):
    id: int
    created_at: Optional[str] = None
    updated_at: Optional[str] = None

class CategorySummary(BaseModel):
    category: str
    count: int
    subcategories: List[str]

class AdminLoginRequest(BaseModel):
    username: str
    password: str

class AdminLoginResponse(BaseModel):
    authenticated: bool
    message: str
    token: Optional[str] = None

class ExcelUploadResponse(BaseModel):
    success: bool
    message: str
    inserted_count: int
    updated_count: int
    total_records: int


class OrderItemInput(BaseModel):
    product_id: Optional[int] = None
    title: Optional[str] = None
    quantity: int = Field(default=1, ge=1)


class OrderItemResponse(BaseModel):
    id: int
    order_id: int
    product_id: Optional[int] = None
    title: str
    category: Optional[str] = ""
    subcategory: Optional[str] = ""
    price: float
    mrp: float
    quantity: int = 1
    primary_image: Optional[str] = None


class OrderCreate(BaseModel):
    customer_name: str = Field(default="Guest Customer", min_length=1)
    phone: Optional[str] = ""
    shipping_address: str = Field(default="Hyderabad, Telangana", min_length=1)
    payment_method: Optional[str] = "Cash on Delivery"
    items: List[OrderItemInput] = Field(..., min_length=1)


class OrderCancelRequest(BaseModel):
    reason: Optional[str] = "Cancelled by customer"


class OrderStatusUpdateRequest(BaseModel):
    status: str


class OrderResponse(BaseModel):
    id: int
    order_code: str
    customer_name: str
    phone: Optional[str] = ""
    shipping_address: Optional[str] = ""
    payment_method: Optional[str] = "Cash on Delivery"
    total_amount: float
    total_mrp: float
    total_discount: float
    status: str
    courier_partner: Optional[str] = "Delhivery Express"
    tracking_number: Optional[str] = None
    estimated_delivery: Optional[str] = "2-4 Business Days"
    cancellation_reason: Optional[str] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None
    items: List[OrderItemResponse] = Field(default_factory=list)
    tracking_steps: List[dict] = Field(default_factory=list)


class SupportNotifyRequest(BaseModel):
    issue_summary: str = Field(..., min_length=1)
    customer_name: Optional[str] = "Customer"
    customer_contact: Optional[str] = ""
    order_id: Optional[str] = ""
    category: Optional[str] = "General Support"
    priority: Optional[str] = "Medium"
    source: Optional[str] = "Ask Akki AI Agent"


class SupportNotifyResponse(BaseModel):
    success: bool
    message: str
    channel: Optional[str] = None
    ts: Optional[str] = None
    skipped: bool = False
