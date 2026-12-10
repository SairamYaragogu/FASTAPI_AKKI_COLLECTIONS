import importlib.util
import json
import os
import re
import sys

import requests
from typing import Any, Callable, Dict, List, Optional


def tool(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Decorator marking a function as an Ask Akki agent tool."""
    return fn

try:
    from .openai_service import client, CHAT_MODEL, generate_answer
    from .retrieve import retrieve_documents
except (ImportError, ValueError):
    from openai_service import client, CHAT_MODEL, generate_answer
    from retrieve import retrieve_documents

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

_root_cfg_path = os.path.join(PROJECT_ROOT, "config.py")
_spec = importlib.util.spec_from_file_location("akki_root_config", _root_cfg_path)
if _spec and _spec.loader:
    _root_cfg = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(_root_cfg)
    BACKEND_URL = getattr(_root_cfg, "BACKEND_URL", "http://127.0.0.1:8000")
else:
    BACKEND_URL = f"http://{os.getenv('FASTAPI_HOST', '127.0.0.1')}:{os.getenv('FASTAPI_PORT', '8000')}"


# ==============================================================================
# 1. TOOLS (Action Functions)
# ==============================================================================
@tool
def search_catalog(
    query: str = "",
    category: str = "",
    max_price: Optional[float] = None,
    limit: int = 8,
) -> Dict[str, Any]:
    """Search products in the live AKKI LATEST COLLECTIONS catalog."""
    params: Dict[str, Any] = {"limit": limit}
    if query and query.strip():
        params["search"] = query.strip()
    if category and category.strip() and category.strip().lower() != "all":
        params["category"] = category.strip()
    if max_price is not None:
        params["max_price"] = max_price

    try:
        resp = requests.get(f"{BACKEND_URL}/api/products", params=params, timeout=10)
        if resp.status_code == 200:
            products = resp.json()
            compact = [
                {
                    "id": p.get("id"),
                    "title": p.get("title"),
                    "category": p.get("category"),
                    "subcategory": p.get("subcategory"),
                    "price": p.get("price"),
                    "mrp": p.get("mrp"),
                    "discount_pct": p.get("discount_pct"),
                    "stock_status": p.get("stock_status", "In Stock"),
                }
                for p in products
            ]
            return {"success": True, "count": len(compact), "products": compact}
        return {"success": False, "error": f"Catalog API returned {resp.status_code}"}
    except Exception as e:
        return {"success": False, "error": str(e)}

@tool
def place_order(
    items: List[Dict[str, Any]],
    customer_name: str,
    shipping_address: str,
    phone: str = "",
    payment_method: str = "Cash on Delivery",
) -> Dict[str, Any]:
    """Place a new customer order via the FastAPI backend."""
    payload = {
        "customer_name": customer_name.strip() if customer_name else "Guest Customer",
        "phone": phone.strip() if phone else "",
        "shipping_address": shipping_address.strip() if shipping_address else "Hyderabad, Telangana",
        "payment_method": payment_method.strip() if payment_method else "Cash on Delivery",
        "items": items,
    }
    try:
        resp = requests.post(f"{BACKEND_URL}/api/orders", json=payload, timeout=10)
        if resp.status_code in (200, 201):
            order = resp.json()
            return {"success": True, "message": "Order placed successfully.", "order": order}
        detail = resp.json().get("detail", resp.text) if resp.content else f"HTTP {resp.status_code}"
        return {"success": False, "error": detail}
    except Exception as e:
        return {"success": False, "error": str(e)}

@tool
def list_orders(
    customer_name: str = "",
    phone: str = "",
    status: str = "",
    limit: int = 20,
) -> Dict[str, Any]:
    """Retrieve the customer's ordered list."""
    params: Dict[str, Any] = {"limit": limit}
    if customer_name and customer_name.strip():
        params["customer_name"] = customer_name.strip()
    if phone and phone.strip():
        params["phone"] = phone.strip()
    if status and status.strip():
        params["status"] = status.strip()

    try:
        resp = requests.get(f"{BACKEND_URL}/api/orders", params=params, timeout=10)
        if resp.status_code == 200:
            orders = resp.json()
            return {"success": True, "count": len(orders), "orders": orders}
        return {"success": False, "error": f"Orders API returned {resp.status_code}"}
    except Exception as e:
        return {"success": False, "error": str(e)}

@tool
def get_order_info(oid: str) -> Dict[str, Any]:
    """Track and retrieve full order details by Order ID / Order Code (e.g., ORD-1001)."""
    if not oid or not str(oid).strip():
        return {"success": False, "error": "Order ID (oid) is required."}
    try:
        resp = requests.get(f"{BACKEND_URL}/api/orders/{str(oid).strip()}", timeout=10)
        if resp.status_code == 200:
            return {"success": True, "order": resp.json()}
        if resp.status_code == 404:
            return {"success": False, "error": f"Order '{oid}' was not found."}
        return {"success": False, "error": f"Order API returned {resp.status_code}"}
    except Exception as e:
        return {"success": False, "error": str(e)}

@tool
def cancel_order(oid: str, reason: str = "Cancelled by customer via Ask Akki") -> Dict[str, Any]:
    """Cancel an existing order by Order ID / Order Code (e.g., ORD-1001)."""
    if not oid or not str(oid).strip():
        return {"success": False, "error": "Order ID (oid) is required."}
    try:
        resp = requests.post(
            f"{BACKEND_URL}/api/orders/{str(oid).strip()}/cancel",
            json={"reason": reason or "Cancelled by customer via Ask Akki"},
            timeout=10,
        )
        if resp.status_code == 200:
            return resp.json()
        detail = resp.json().get("detail", resp.text) if resp.content else f"HTTP {resp.status_code}"
        return {"success": False, "error": detail}
    except Exception as e:
        return {"success": False, "error": str(e)}

@tool
def search_knowledge_base(question: str) -> Dict[str, Any]:
    """Answer store policy, shipping, return, payment, and general product questions via Advanced RAG."""
    try:
        res = retrieve_documents(question, verbose=True)
        chunks = res.get("chunks", [])
        answer = generate_answer(question, chunks, verbose=True)
        return {"success": True, "answer": answer}
    except Exception as e:
        return {"success": False, "error": str(e)}

@tool
def notify_support_team(
    issue_summary: str,
    customer_name: str = "Customer",
    customer_contact: str = "",
    order_id: str = "",
    category: str = "General Support",
    priority: str = "Medium",
) -> Dict[str, Any]:
    """Escalate or forward a customer request, complaint, or support ticket to the #support-team Slack channel."""
    if not issue_summary or not str(issue_summary).strip():
        return {"success": False, "error": "issue_summary is required."}

    resolved_order_id = (order_id or "").strip()
    if not resolved_order_id:
        match = re.search(r"\bORD-\d+\b", str(issue_summary), re.IGNORECASE)
        if match:
            resolved_order_id = match.group(0).upper()

    resolved_name = (customer_name or "").strip()
    resolved_contact = (customer_contact or "").strip()
    needs_name = not resolved_name or resolved_name.lower() in ("customer", "unknown", "n/a", "not provided")
    needs_contact = not resolved_contact or resolved_contact.lower() in ("not provided", "n/a", "none", "unknown")

    if resolved_order_id and (needs_name or needs_contact):
        try:
            o_resp = requests.get(f"{BACKEND_URL}/api/orders/{resolved_order_id}", timeout=5)
            if o_resp.status_code == 200:
                order_data = o_resp.json()
                resolved_order_id = order_data.get("order_code") or resolved_order_id
                if needs_name and order_data.get("customer_name"):
                    resolved_name = str(order_data["customer_name"]).strip()
                if needs_contact and order_data.get("phone"):
                    resolved_contact = str(order_data["phone"]).strip()
        except Exception:
            pass

    payload = {
        "issue_summary": str(issue_summary).strip(),
        "customer_name": resolved_name or "Customer",
        "customer_contact": resolved_contact,
        "order_id": resolved_order_id,
        "category": (category or "General Support").strip(),
        "priority": (priority or "Medium").strip(),
        "source": "Ask Akki AI Agent",
    }
    try:
        resp = requests.post(f"{BACKEND_URL}/api/support/notify", json=payload, timeout=10)
        if resp.status_code == 200:
            return resp.json()
        detail = resp.json().get("detail", resp.text) if resp.content else f"HTTP {resp.status_code}"
        return {"success": False, "error": detail}
    except Exception as e:
        return {"success": False, "error": str(e)}


# ==============================================================================
# 2. TOOLS LIST (Bound to LLM)
# ==============================================================================

TOOLS_SCHEMA = [
    {
        "type": "function",
        "function": {
            "name": "search_catalog",
            "description": "Search products in the live AKKI LATEST COLLECTIONS catalog by keyword, category, or max price. Use this to find product IDs, titles, prices, and stock availability before placing an order.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Search keyword (e.g., 'Banarasi', 'Cotton Dress', 'Kurti')."},
                    "category": {"type": "string", "description": "Optional category filter (e.g., 'Saree', 'Dress Material', 'Dress', 'Cotton Dress')."},
                    "max_price": {"type": "number", "description": "Optional maximum price in INR."},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "place_order",
            "description": "Place a new customer order for one or more products. Requires customer_name, shipping_address, and items (each with product_id or title, and quantity).",
            "parameters": {
                "type": "object",
                "properties": {
                    "items": {
                        "type": "array",
                        "description": "List of items to order.",
                        "items": {
                            "type": "object",
                            "properties": {
                                "product_id": {"type": "integer", "description": "Numeric product ID from the catalog."},
                                "title": {"type": "string", "description": "Product title if product_id is unknown."},
                                "quantity": {"type": "integer", "description": "Quantity to order (default 1)."},
                            },
                        },
                    },
                    "customer_name": {"type": "string", "description": "Full name of the customer."},
                    "phone": {"type": "string", "description": "Customer phone number."},
                    "shipping_address": {"type": "string", "description": "Delivery address including city and pin code."},
                    "payment_method": {
                        "type": "string",
                        "description": "Payment method: 'Cash on Delivery', 'UPI', 'Credit/Debit Card', or 'Net Banking'.",
                    },
                },
                "required": ["items", "customer_name", "shipping_address"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_orders",
            "description": "Get the ordered list of customer orders, optionally filtered by customer_name, phone, or status.",
            "parameters": {
                "type": "object",
                "properties": {
                    "customer_name": {"type": "string", "description": "Optional customer name filter."},
                    "phone": {"type": "string", "description": "Optional phone number filter."},
                    "status": {"type": "string", "description": "Optional status filter (e.g., 'Order Placed', 'Shipped', 'Delivered', 'Cancelled')."},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_order_info",
            "description": "Track an order and get its full details, status, tracking steps, courier partner, and AWB tracking number using its Order ID (oid), such as 'ORD-1001' or '1'.",
            "parameters": {
                "type": "object",
                "properties": {
                    "oid": {"type": "string", "description": "The Order ID or Order Code (e.g., 'ORD-1001' or '1')."},
                },
                "required": ["oid"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "cancel_order",
            "description": "Cancel an existing order using its Order ID (oid), such as 'ORD-1001' or '1'.",
            "parameters": {
                "type": "object",
                "properties": {
                    "oid": {"type": "string", "description": "The Order ID or Order Code to cancel (e.g., 'ORD-1001')."},
                    "reason": {"type": "string", "description": "Optional reason for cancellation."},
                },
                "required": ["oid"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_knowledge_base",
            "description": "Search AKKI LATEST COLLECTIONS store policies, shipping rules, COD limits, return/replacement policy, and general catalog Q&A.",
            "parameters": {
                "type": "object",
                "properties": {
                    "question": {"type": "string", "description": "The customer's question."},
                },
                "required": ["question"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "notify_support_team",
            "description": "Automatically send a message to the #support-team Slack channel when a customer needs human support, reports a damaged/wrong item, requests a return/replacement, has a payment/refund complaint, or has an issue that cannot be resolved automatically.",
            "parameters": {
                "type": "object",
                "properties": {
                    "issue_summary": {"type": "string", "description": "Clear summary of the customer's issue or request."},
                    "customer_name": {"type": "string", "description": "Customer's name if known (default 'Customer')."},
                    "customer_contact": {"type": "string", "description": "Customer's phone number or email if provided."},
                    "order_id": {"type": "string", "description": "Related Order ID/Code if applicable (e.g., 'ORD-1001')."},
                    "category": {
                        "type": "string",
                        "description": "Support category: 'Order Issue', 'Return/Replacement', 'Payment/Refund', 'Product Inquiry', 'Complaint', or 'General Support'.",
                    },
                    "priority": {
                        "type": "string",
                        "description": "Urgency level: 'Low', 'Medium', 'High', or 'Urgent'.",
                    },
                },
                "required": ["issue_summary"],
            },
        },
    },
]

TOOL_REGISTRY = {
    "search_catalog": search_catalog,
    "place_order": place_order,
    "list_orders": list_orders,
    "get_order_info": get_order_info,
    "cancel_order": cancel_order,
    "search_knowledge_base": search_knowledge_base,
    "notify_support_team": notify_support_team,
}


# ==============================================================================
# 3. AGENTIC AI LOOP (LLM <-> Tool Selection <-> Invoke Tool <-> Final Response)
# ==============================================================================

def run_ask_akki_agent(
    user_message: str,
    chat_history: Optional[List[Dict[str, Any]]] = None,
    cart_items: Optional[List[Dict[str, Any]]] = None,
    verbose: bool = True,
) -> Dict[str, Any]:
    """
    Executes the Ask Akki tool-calling agent loop:
    User -> Agentic AI App -> LLM (with bound tools) -> Tool Selection -> Invoke Tool -> Tool Response -> LLM -> Final Response.
    """
    cart_summary = "Empty"
    if cart_items:
        cart_summary = json.dumps(
            [
                {
                    "product_id": item.get("id"),
                    "title": item.get("title"),
                    "price": item.get("price"),
                    "quantity": item.get("quantity", 1),
                }
                for item in cart_items
            ]
        )

    system_prompt = (
        "You are 'Ask Akki', the friendly, helpful AI Shopping & Order Assistant for AKKI LATEST COLLECTIONS.\n"
        "You have tools bound to you to:\n"
        "1. Search the live product catalog (`search_catalog`).\n"
        "2. Place customer orders (`place_order`).\n"
        "3. View the customer's ordered list (`list_orders`).\n"
        "4. Track any order (`get_order_info`).\n"
        "5. Cancel an order (`cancel_order`).\n"
        "6. Answer store policy, shipping, return, and product knowledge questions (`search_knowledge_base`).\n"
        "7. Escalate or forward customer support requests, complaints, damaged/wrong item reports, return/replacement requests, or human-assistance requests to the Support Team on Slack (`notify_support_team`).\n\n"
        f"Current Shopping Cart Items: {cart_summary}\n\n"
        "Guidelines:\n"
        "- Always use the appropriate tool instead of guessing order details, order status, or product availability.\n"
        "- To place an order: make sure you know the product(s) (from the user's request, `search_catalog`, or their cart), "
        "plus `customer_name` and `shipping_address`. If `customer_name` or `shipping_address` is missing, politely ask the user for them before calling `place_order`.\n"
        "- When an order is placed, clearly show the Order Code (e.g., ORD-1001), items, total amount in ₹, status, courier partner, and tracking number.\n"
        "- When tracking an order (`get_order_info`), show the current status, courier partner, AWB tracking number, estimated delivery, and progress steps.\n"
        "- If the user asks to see their orders, call `list_orders` and format them cleanly.\n"
        "- When a customer asks to speak to support/human, reports a damaged/defective/wrong product, requests a return/replacement, or has an unresolved complaint, if an Order ID is mentioned and customer name/contact are not in the chat, call `get_order_info` first (or pass `order_id`) and then call `notify_support_team` immediately with all relevant details (order_id, customer_name, customer_contact, issue_summary, category, priority) and confirm to the customer that the Support Team has been notified.\n"
        "- Keep responses concise, polite, and easy to read in a small chat window."
    )

    messages: List[Dict[str, Any]] = [{"role": "system", "content": system_prompt}]

    if chat_history:
        for msg in chat_history[-8:]:
            role = msg.get("role")
            content = msg.get("content")
            if role in ("user", "assistant") and content:
                messages.append({"role": role, "content": content})

    # Ensure the latest user message is at the end
    if not messages or messages[-1].get("role") != "user" or messages[-1].get("content") != user_message:
        messages.append({"role": "user", "content": user_message})

    tools_used: List[str] = []
    order_placed = False
    order_cancelled = False
    support_notified = False
    max_iterations = 6

    if verbose:
        print("\n" + "=" * 80)
        print("🤖 [ASK AKKI AGENT] NEW TASK RECEIVED")
        print(f"   👤 User: {user_message}")
        print("=" * 80)

    for step in range(max_iterations):
        response = client.chat.completions.create(
            model=CHAT_MODEL,
            messages=messages,
            tools=TOOLS_SCHEMA,
            tool_choice="auto",
        )
        assistant_msg = response.choices[0].message

        if not assistant_msg.tool_calls:
            final_text = (assistant_msg.content or "").strip()
            if verbose:
                print(f"   💬 [FINAL RESPONSE] {final_text[:160]}...")
                print("=" * 80 + "\n")
            return {
                "answer": final_text or "How can I help you with your orders or shopping today?",
                "tools_used": tools_used,
                "order_placed": order_placed,
                "order_cancelled": order_cancelled,
                "support_notified": support_notified,
            }

        # Append the assistant message containing tool_calls
        messages.append({
            "role": "assistant",
            "content": assistant_msg.content or "",
            "tool_calls": [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {
                        "name": tc.function.name,
                        "arguments": tc.function.arguments,
                    },
                }
                for tc in assistant_msg.tool_calls
            ],
        })

        # Invoke each selected tool
        for tc in assistant_msg.tool_calls:
            fn_name = tc.function.name
            tools_used.append(fn_name)
            try:
                fn_args = json.loads(tc.function.arguments or "{}")
            except json.JSONDecodeError:
                fn_args = {}

            if verbose:
                print(f"   🛠️ [TOOL SELECTION | Step {step + 1}] {fn_name}({fn_args})")

            tool_fn = TOOL_REGISTRY.get(fn_name)
            if tool_fn:
                tool_result = tool_fn(**fn_args)
            else:
                tool_result = {"success": False, "error": f"Unknown tool '{fn_name}'."}

            if fn_name == "place_order" and tool_result.get("success"):
                order_placed = True
            if fn_name == "cancel_order" and tool_result.get("success"):
                order_cancelled = True
            if fn_name == "notify_support_team" and tool_result.get("success"):
                support_notified = True

            if verbose:
                print(f"   📦 [TOOL RESPONSE] {str(tool_result)[:200]}...")

            messages.append({
                "role": "tool",
                "tool_call_id": tc.id,
                "content": json.dumps(tool_result, default=str),
            })

    return {
        "answer": "I have processed your request. Please check your Orders page or let me know if you need anything else!",
        "tools_used": tools_used,
        "order_placed": order_placed,
        "order_cancelled": order_cancelled,
        "support_notified": support_notified,
    }
