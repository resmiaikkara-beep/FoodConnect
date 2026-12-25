import sqlite3
import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATABASE_PATH = os.path.join(BASE_DIR, "foodconnect.db")


def get_db_connection():
    connection = sqlite3.connect(DATABASE_PATH, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def create_tables():
    connection = get_db_connection()
    cursor = connection.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('Donor', 'Receiver', 'Both')),
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS food_listings (
            food_id INTEGER PRIMARY KEY AUTOINCREMENT,
            donor_id INTEGER NOT NULL,
            food_name TEXT NOT NULL,
            quantity REAL NOT NULL CHECK(quantity > 0),
            food_description TEXT,
            pickup_location TEXT NOT NULL,
            expiry_date TEXT NOT NULL,
            status TEXT DEFAULT 'Available',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (donor_id) REFERENCES users(user_id)
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS food_requests (
            request_id INTEGER PRIMARY KEY AUTOINCREMENT,
            food_id INTEGER NOT NULL,
            receiver_id INTEGER NOT NULL,
            requested_quantity REAL NOT NULL CHECK(requested_quantity > 0),
            request_status TEXT DEFAULT 'Pending',
            requested_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (food_id) REFERENCES food_listings(food_id),
            FOREIGN KEY (receiver_id) REFERENCES users(user_id)
        )
    """)

    columns = [
        row["name"] for row in cursor.execute(
            "PRAGMA table_info(food_listings)"
        ).fetchall()
    ]
    if "available_until" not in columns:
        cursor.execute("""
            ALTER TABLE food_listings ADD COLUMN available_until TEXT
        """)
        cursor.execute("""
            UPDATE food_listings
            SET available_until = expiry_date || 'T23:59'
            WHERE available_until IS NULL
        """)

    columns = [
        row["name"] for row in cursor.execute(
            "PRAGMA table_info(food_listings)"
        ).fetchall()
    ]
    if "delivery_option" not in columns:
        cursor.execute("""
            ALTER TABLE food_listings
            ADD COLUMN delivery_option TEXT NOT NULL DEFAULT 'Self Pickup'
        """)

    connection.commit()
    connection.close()


if __name__ == "__main__":
    create_tables()
    print("FoodConnect database is ready.")
