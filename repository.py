import json
from typing import List, Optional, Dict, Any, Tuple
from database import get_connection

def serialize_images(image_urls: List[str]) -> str:
    return json.dumps(image_urls if image_urls else [])

def deserialize_images(raw: Any) -> List[str]:
    if not raw:
        return []
    if isinstance(raw, list):
        return raw
    try:
        data = json.loads(raw)
        if isinstance(data, list):
            return data
    except Exception:
        pass
    # fallback to comma/newline split
    return [u.strip() for u in str(raw).split(",") if u.strip()]

def row_to_product(row: dict) -> dict:
    if not row:
        return {}
    product = dict(row)
    product["image_urls"] = deserialize_images(product.get("image_urls"))
    if "created_at" in product and product["created_at"]:
        product["created_at"] = str(product["created_at"])
    if "updated_at" in product and product["updated_at"]:
        product["updated_at"] = str(product["updated_at"])
    if "price" in product:
        product["price"] = float(product["price"])
    if "mrp" in product:
        product["mrp"] = float(product["mrp"])
    if "rating" in product:
        product["rating"] = float(product["rating"])
    return product

def get_categories_summary() -> List[Dict[str, Any]]:
    conn = get_connection()
    try:
        cursor = conn.cursor(dictionary=True)
        query = """
        SELECT category, subcategory, COUNT(*) as cnt
        FROM products
        GROUP BY category, subcategory
        ORDER BY category ASC, subcategory ASC
        """
        cursor.execute(query)
        rows = cursor.fetchall()
        
        categories_dict = {}
        for r in rows:
            cat = r["category"]
            sub = r["subcategory"]
            cnt = r["cnt"]
            if cat not in categories_dict:
                categories_dict[cat] = {
                    "category": cat,
                    "count": 0,
                    "subcategories": []
                }
            categories_dict[cat]["count"] += cnt
            if sub not in categories_dict[cat]["subcategories"]:
                categories_dict[cat]["subcategories"].append(sub)
                
        return list(categories_dict.values())
    finally:
        conn.close()

def get_subcategories(category: Optional[str] = None) -> List[str]:
    conn = get_connection()
    try:
        cursor = conn.cursor()
        if category and category != "All":
            cursor.execute("SELECT DISTINCT subcategory FROM products WHERE category = %s ORDER BY subcategory ASC", (category,))
        else:
            cursor.execute("SELECT DISTINCT subcategory FROM products ORDER BY subcategory ASC")
        return [r[0] for r in cursor.fetchall() if r[0]]
    finally:
        conn.close()

def get_products(
    category: Optional[str] = None,
    subcategory: Optional[str] = None,
    search: Optional[str] = None,
    min_price: Optional[float] = None,
    max_price: Optional[float] = None,
    sort_by: Optional[str] = None,
    limit: int = 200,
    offset: int = 0
) -> List[dict]:
    conn = get_connection()
    try:
        cursor = conn.cursor(dictionary=True)
        conditions = []
        params = []

        if category and category.lower() != "all":
            conditions.append("category = %s")
            params.append(category)

        if subcategory and subcategory.lower() != "all":
            conditions.append("subcategory = %s")
            params.append(subcategory)

        if search and search.strip():
            kw = f"%{search.strip()}%"
            conditions.append("(title LIKE %s OR description LIKE %s OR category LIKE %s OR subcategory LIKE %s)")
            params.extend([kw, kw, kw, kw])

        if min_price is not None:
            conditions.append("price >= %s")
            params.append(min_price)

        if max_price is not None:
            conditions.append("price <= %s")
            params.append(max_price)

        where_clause = " WHERE " + " AND ".join(conditions) if conditions else ""

        order_clause = " ORDER BY CASE WHEN sno IS NULL THEN 1 ELSE 0 END, sno ASC, id ASC"
        if sort_by == "price_asc":
            order_clause = " ORDER BY price ASC"
        elif sort_by == "price_desc":
            order_clause = " ORDER BY price DESC"
        elif sort_by == "rating_desc":
            order_clause = " ORDER BY rating DESC"
        elif sort_by == "discount_desc":
            order_clause = " ORDER BY discount_pct DESC"
        elif sort_by == "newest":
            order_clause = " ORDER BY id DESC"

        query = f"SELECT * FROM products {where_clause} {order_clause} LIMIT %s OFFSET %s"
        params.extend([limit, offset])

        cursor.execute(query, tuple(params))
        rows = cursor.fetchall()
        return [row_to_product(r) for r in rows]
    finally:
        conn.close()

def get_product_by_id(product_id: int) -> Optional[dict]:
    conn = get_connection()
    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT * FROM products WHERE id = %s", (product_id,))
        row = cursor.fetchone()
        return row_to_product(row) if row else None
    finally:
        conn.close()

def bulk_upsert_products(product_list: List[dict], sync_mode: bool = False) -> Tuple[int, int]:
    """
    Upserts a list of product dictionaries into the database.
    If sync_mode is True, table is cleared and repopulated strictly from the uploaded list.
    """
    conn = get_connection()
    inserted = 0
    updated = 0
    try:
        cursor = conn.cursor(dictionary=True)
        if sync_mode:
            cursor.execute("TRUNCATE TABLE products")
            for item in product_list:
                img_json = serialize_images(item.get("image_urls", []))
                primary_img = item.get("primary_image")
                if not primary_img and item.get("image_urls"):
                    primary_img = item["image_urls"][0]

                insert_sql = """
                INSERT INTO products (
                    sno, category, subcategory, title, description,
                    price, mrp, discount_pct, rating, reviews_count,
                    image_urls, primary_image, stock_status
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """
                cursor.execute(insert_sql, (
                    item.get("sno"),
                    item.get("category"),
                    item.get("subcategory"),
                    item.get("title"),
                    item.get("description"),
                    item.get("price"),
                    item.get("mrp"),
                    item.get("discount_pct", 0),
                    item.get("rating", 4.3),
                    item.get("reviews_count", 120),
                    img_json,
                    primary_img,
                    item.get("stock_status", "In Stock")
                ))
                inserted += 1

            conn.commit()
            return inserted, 0

        for item in product_list:
            sno = item.get("sno")
            # If sno is present, match strictly by sno to prevent different products with the same title from overwriting
            existing = None
            if sno is not None:
                cursor.execute("SELECT id FROM products WHERE sno = %s", (sno,))
                existing = cursor.fetchone()
            elif item.get("title") and item.get("category"):
                cursor.execute("SELECT id FROM products WHERE title = %s AND category = %s", (item["title"], item["category"]))
                existing = cursor.fetchone()

            img_json = serialize_images(item.get("image_urls", []))
            primary_img = item.get("primary_image")
            if not primary_img and item.get("image_urls"):
                primary_img = item["image_urls"][0]

            if existing:
                update_sql = """
                UPDATE products SET
                    sno = %s, category = %s, subcategory = %s, title = %s,
                    description = %s, price = %s, mrp = %s, discount_pct = %s,
                    rating = %s, reviews_count = %s, image_urls = %s,
                    primary_image = %s, stock_status = %s
                WHERE id = %s
                """
                cursor.execute(update_sql, (
                    item.get("sno"),
                    item.get("category"),
                    item.get("subcategory"),
                    item.get("title"),
                    item.get("description"),
                    item.get("price"),
                    item.get("mrp"),
                    item.get("discount_pct", 0),
                    item.get("rating", 4.3),
                    item.get("reviews_count", 120),
                    img_json,
                    primary_img,
                    item.get("stock_status", "In Stock"),
                    existing["id"]
                ))
                updated += 1
            else:
                insert_sql = """
                INSERT INTO products (
                    sno, category, subcategory, title, description,
                    price, mrp, discount_pct, rating, reviews_count,
                    image_urls, primary_image, stock_status
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """
                cursor.execute(insert_sql, (
                    item.get("sno"),
                    item.get("category"),
                    item.get("subcategory"),
                    item.get("title"),
                    item.get("description"),
                    item.get("price"),
                    item.get("mrp"),
                    item.get("discount_pct", 0),
                    item.get("rating", 4.3),
                    item.get("reviews_count", 120),
                    img_json,
                    primary_img,
                    item.get("stock_status", "In Stock")
                ))
                inserted += 1

        conn.commit()
        return inserted, updated
    finally:
        conn.close()

def delete_product(product_id: int) -> bool:
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM products WHERE id = %s", (product_id,))
        conn.commit()
        return cursor.rowcount > 0
    finally:
        conn.close()

def get_stats() -> dict:
    conn = get_connection()
    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT COUNT(*) as total_products FROM products")
        total_p = cursor.fetchone()["total_products"]
        
        cursor.execute("SELECT COUNT(DISTINCT category) as total_categories FROM products")
        total_c = cursor.fetchone()["total_categories"]
        
        cursor.execute("SELECT COUNT(DISTINCT subcategory) as total_subcategories FROM products")
        total_s = cursor.fetchone()["total_subcategories"]
        
        cursor.execute("SELECT AVG(price) as avg_price, MIN(price) as min_price, MAX(price) as max_price FROM products")
        price_stats = cursor.fetchone()

        return {
            "total_products": total_p,
            "total_categories": total_c,
            "total_subcategories": total_s,
            "avg_price": round(price_stats["avg_price"] or 0, 2),
            "min_price": float(price_stats["min_price"] or 0),
            "max_price": float(price_stats["max_price"] or 0)
        }
    finally:
        conn.close()


# ==============================================================================
# ORDER MANAGEMENT REPOSITORY
# ==============================================================================

ORDER_STATUS_FLOW = [
    "Order Placed",
    "Confirmed",
    "Packed",
    "Shipped",
    "Out for Delivery",
    "Delivered",
]

COURIER_PARTNERS = ["Delhivery Express", "BlueDart", "DTDC Express"]


def build_tracking_steps(status: str) -> List[Dict[str, Any]]:
    """Build structured tracking timeline steps for an order status."""
    if status == "Cancelled":
        return [
            {"step": "Order Placed", "completed": True, "current": False},
            {"step": "Cancelled", "completed": True, "current": True},
        ]

    current_idx = ORDER_STATUS_FLOW.index(status) if status in ORDER_STATUS_FLOW else 0
    steps = []
    for idx, step_name in enumerate(ORDER_STATUS_FLOW):
        steps.append({
            "step": step_name,
            "completed": idx <= current_idx,
            "current": idx == current_idx,
        })
    return steps


def _row_to_order_item(row: dict) -> dict:
    item = dict(row)
    item["price"] = float(item.get("price", 0))
    item["mrp"] = float(item.get("mrp", 0))
    item["quantity"] = int(item.get("quantity", 1))
    return item


def _row_to_order(row: dict, items: List[dict]) -> dict:
    order = dict(row)
    order["total_amount"] = float(order.get("total_amount", 0))
    order["total_mrp"] = float(order.get("total_mrp", 0))
    order["total_discount"] = float(order.get("total_discount", 0))
    if order.get("created_at"):
        order["created_at"] = str(order["created_at"])
    if order.get("updated_at"):
        order["updated_at"] = str(order["updated_at"])
    order["items"] = items
    order["tracking_steps"] = build_tracking_steps(order.get("status", "Order Placed"))
    return order


def create_order(order_data: dict) -> dict:
    """Create a new order and its line items in MySQL."""
    items_input = order_data.get("items") or []
    if not items_input:
        raise ValueError("Order must contain at least one item.")

    conn = get_connection()
    try:
        cursor = conn.cursor(dictionary=True)
        resolved_items = []
        total_amount = 0.0
        total_mrp = 0.0

        for req_item in items_input:
            product = None
            pid = req_item.get("product_id")
            title = (req_item.get("title") or "").strip()
            qty = max(1, int(req_item.get("quantity", 1)))

            if pid is not None:
                cursor.execute("SELECT * FROM products WHERE id = %s", (pid,))
                product = cursor.fetchone()
            elif title:
                cursor.execute("SELECT * FROM products WHERE LOWER(title) = LOWER(%s) LIMIT 1", (title,))
                product = cursor.fetchone()
                if not product:
                    cursor.execute("SELECT * FROM products WHERE title LIKE %s ORDER BY id ASC LIMIT 1", (f"%{title}%",))
                    product = cursor.fetchone()

            if not product:
                raise ValueError(f"Product not found for item: {title or pid}")

            if str(product.get("stock_status", "In Stock")).strip().lower() == "out of stock":
                raise ValueError(f"Product '{product['title']}' is currently Out of Stock.")

            price = float(product["price"])
            mrp = float(product["mrp"]) if product.get("mrp") else price
            primary_img = product.get("primary_image")
            if not primary_img:
                imgs = deserialize_images(product.get("image_urls"))
                primary_img = imgs[0] if imgs else None

            resolved_items.append({
                "product_id": product["id"],
                "title": product["title"],
                "category": product.get("category", ""),
                "subcategory": product.get("subcategory", ""),
                "price": price,
                "mrp": mrp,
                "quantity": qty,
                "primary_image": primary_img,
            })
            total_amount += price * qty
            total_mrp += mrp * qty

        total_discount = max(0.0, total_mrp - total_amount)
        temp_code = f"TEMP-{id(order_data)}"

        insert_order_sql = """
        INSERT INTO orders (
            order_code, customer_name, phone, shipping_address, payment_method,
            total_amount, total_mrp, total_discount, status, courier_partner,
            tracking_number, estimated_delivery
        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """
        cursor.execute(insert_order_sql, (
            temp_code,
            (order_data.get("customer_name") or "Guest Customer").strip(),
            (order_data.get("phone") or "").strip(),
            (order_data.get("shipping_address") or "Hyderabad, Telangana").strip(),
            (order_data.get("payment_method") or "Cash on Delivery").strip(),
            round(total_amount, 2),
            round(total_mrp, 2),
            round(total_discount, 2),
            "Order Placed",
            "Delhivery Express",
            None,
            "2-4 Business Days",
        ))
        order_id = cursor.lastrowid
        order_code = f"ORD-{1000 + order_id}"
        tracking_number = f"AWB{100000 + order_id}"
        courier = COURIER_PARTNERS[order_id % len(COURIER_PARTNERS)]

        cursor.execute(
            "UPDATE orders SET order_code = %s, tracking_number = %s, courier_partner = %s WHERE id = %s",
            (order_code, tracking_number, courier, order_id)
        )

        insert_item_sql = """
        INSERT INTO order_items (
            order_id, product_id, title, category, subcategory, price, mrp, quantity, primary_image
        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        """
        for item in resolved_items:
            cursor.execute(insert_item_sql, (
                order_id,
                item["product_id"],
                item["title"],
                item["category"],
                item["subcategory"],
                item["price"],
                item["mrp"],
                item["quantity"],
                item["primary_image"],
            ))

        conn.commit()
        return get_order_by_identifier(order_code)
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_order_by_identifier(oid: Any) -> Optional[dict]:
    """Fetch a single order by order_code (e.g. ORD-1001) or numeric ID."""
    if oid is None:
        return None
    oid_str = str(oid).strip()
    if not oid_str:
        return None

    conn = get_connection()
    try:
        cursor = conn.cursor(dictionary=True)
        if oid_str.isdigit():
            cursor.execute("SELECT * FROM orders WHERE id = %s OR UPPER(order_code) = UPPER(%s)", (int(oid_str), oid_str))
        else:
            cursor.execute("SELECT * FROM orders WHERE UPPER(order_code) = UPPER(%s)", (oid_str,))
        order_row = cursor.fetchone()
        if not order_row:
            return None

        cursor.execute("SELECT * FROM order_items WHERE order_id = %s ORDER BY id ASC", (order_row["id"],))
        item_rows = cursor.fetchall()
        items = [_row_to_order_item(r) for r in item_rows]
        return _row_to_order(order_row, items)
    finally:
        conn.close()


def list_orders(
    customer_name: Optional[str] = None,
    phone: Optional[str] = None,
    status: Optional[str] = None,
    limit: int = 50,
) -> List[dict]:
    """List orders ordered from newest to oldest, with optional filters."""
    conn = get_connection()
    try:
        cursor = conn.cursor(dictionary=True)
        conditions = []
        params: List[Any] = []

        if customer_name and customer_name.strip():
            conditions.append("customer_name LIKE %s")
            params.append(f"%{customer_name.strip()}%")
        if phone and phone.strip():
            conditions.append("phone LIKE %s")
            params.append(f"%{phone.strip()}%")
        if status and status.strip() and status.strip().lower() != "all":
            conditions.append("LOWER(status) = LOWER(%s)")
            params.append(status.strip())

        where_clause = " WHERE " + " AND ".join(conditions) if conditions else ""
        query = f"SELECT * FROM orders {where_clause} ORDER BY id DESC LIMIT %s"
        params.append(limit)
        cursor.execute(query, tuple(params))
        order_rows = cursor.fetchall()

        orders = []
        for order_row in order_rows:
            cursor.execute("SELECT * FROM order_items WHERE order_id = %s ORDER BY id ASC", (order_row["id"],))
            item_rows = cursor.fetchall()
            orders.append(_row_to_order(order_row, [_row_to_order_item(r) for r in item_rows]))
        return orders
    finally:
        conn.close()


def cancel_order(oid: Any, reason: str = "Cancelled by customer") -> Tuple[bool, str, Optional[dict]]:
    """Cancel an existing order if it has not been delivered or already cancelled."""
    order = get_order_by_identifier(oid)
    if not order:
        return False, f"Order '{oid}' was not found.", None

    current_status = order.get("status", "")
    if current_status == "Cancelled":
        return False, f"Order {order['order_code']} is already cancelled.", order
    if current_status in ("Out for Delivery", "Delivered"):
        return (
            False,
            f"Order {order['order_code']} cannot be cancelled because it is already '{current_status}'.",
            order,
        )

    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE orders SET status = %s, cancellation_reason = %s WHERE id = %s",
            ("Cancelled", reason or "Cancelled by customer", order["id"]),
        )
        conn.commit()
    finally:
        conn.close()

    updated = get_order_by_identifier(order["order_code"])
    return True, f"Order {order['order_code']} has been cancelled successfully.", updated


def update_order_status(oid: Any, new_status: str) -> Tuple[bool, str, Optional[dict]]:
    """Update the tracking status of an order."""
    valid_statuses = ORDER_STATUS_FLOW + ["Cancelled"]
    matched = next((s for s in valid_statuses if s.lower() == new_status.strip().lower()), None)
    if not matched:
        return False, f"Invalid status '{new_status}'. Valid options: {', '.join(valid_statuses)}", None

    order = get_order_by_identifier(oid)
    if not order:
        return False, f"Order '{oid}' was not found.", None

    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("UPDATE orders SET status = %s WHERE id = %s", (matched, order["id"]))
        conn.commit()
    finally:
        conn.close()

    updated = get_order_by_identifier(order["order_code"])
    return True, f"Order {order['order_code']} status updated to '{matched}'.", updated
