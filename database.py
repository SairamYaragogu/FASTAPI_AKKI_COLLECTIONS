import mysql.connector
from mysql.connector import pooling
import logging
from config import DB_HOST, DB_USER, DB_PASSWORD, DB_NAME, DB_PORT

logger = logging.getLogger("akki_backend.db")

def ensure_database_exists():
    """Ensure the target database exists in MySQL."""
    try:
        conn = mysql.connector.connect(
            host=DB_HOST,
            user=DB_USER,
            password=DB_PASSWORD,
            port=DB_PORT
        )
        cursor = conn.cursor()
        cursor.execute(f"CREATE DATABASE IF NOT EXISTS `{DB_NAME}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
        cursor.close()
        conn.close()
    except Exception as e:
        logger.error(f"Error ensuring database exists: {e}")
        raise e

def get_connection():
    """Returns a direct connection to MySQL database."""
    return mysql.connector.connect(
        host=DB_HOST,
        user=DB_USER,
        password=DB_PASSWORD,
        database=DB_NAME,
        port=DB_PORT
    )

def init_db():
    """Creates the necessary tables if they do not exist."""
    ensure_database_exists()
    conn = get_connection()
    try:
        cursor = conn.cursor()
        create_table_query = """
        CREATE TABLE IF NOT EXISTS products (
            id INT AUTO_INCREMENT PRIMARY KEY,
            sno INT,
            category VARCHAR(100) NOT NULL,
            subcategory VARCHAR(100) NOT NULL,
            title VARCHAR(255) NOT NULL,
            description TEXT,
            price DECIMAL(10, 2) NOT NULL,
            mrp DECIMAL(10, 2) NOT NULL,
            discount_pct INT DEFAULT 0,
            rating DECIMAL(2, 1) DEFAULT 4.3,
            reviews_count INT DEFAULT 128,
            image_urls LONGTEXT NOT NULL,
            primary_image VARCHAR(1000),
            stock_status VARCHAR(50) DEFAULT 'In Stock',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
            INDEX idx_category (category),
            INDEX idx_subcategory (subcategory),
            INDEX idx_title (title)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
        """
        cursor.execute(create_table_query)

        create_orders_table_query = """
        CREATE TABLE IF NOT EXISTS orders (
            id INT AUTO_INCREMENT PRIMARY KEY,
            order_code VARCHAR(32) NOT NULL UNIQUE,
            customer_name VARCHAR(150) NOT NULL DEFAULT 'Guest Customer',
            phone VARCHAR(30) DEFAULT '',
            shipping_address TEXT,
            payment_method VARCHAR(50) DEFAULT 'Cash on Delivery',
            total_amount DECIMAL(10, 2) NOT NULL DEFAULT 0.00,
            total_mrp DECIMAL(10, 2) NOT NULL DEFAULT 0.00,
            total_discount DECIMAL(10, 2) NOT NULL DEFAULT 0.00,
            status VARCHAR(50) NOT NULL DEFAULT 'Order Placed',
            courier_partner VARCHAR(100) DEFAULT 'Delhivery Express',
            tracking_number VARCHAR(100),
            estimated_delivery VARCHAR(100) DEFAULT '2-4 Business Days',
            cancellation_reason TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
            INDEX idx_order_code (order_code),
            INDEX idx_order_status (status),
            INDEX idx_customer_phone (phone)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
        """
        cursor.execute(create_orders_table_query)

        create_order_items_table_query = """
        CREATE TABLE IF NOT EXISTS order_items (
            id INT AUTO_INCREMENT PRIMARY KEY,
            order_id INT NOT NULL,
            product_id INT,
            title VARCHAR(255) NOT NULL,
            category VARCHAR(100) DEFAULT '',
            subcategory VARCHAR(100) DEFAULT '',
            price DECIMAL(10, 2) NOT NULL,
            mrp DECIMAL(10, 2) NOT NULL,
            quantity INT NOT NULL DEFAULT 1,
            primary_image VARCHAR(1000),
            FOREIGN KEY (order_id) REFERENCES orders(id) ON DELETE CASCADE,
            INDEX idx_order_id (order_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
        """
        cursor.execute(create_order_items_table_query)

        conn.commit()
        cursor.close()
    finally:
        conn.close()
