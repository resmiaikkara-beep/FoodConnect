
from flask import (
    Flask, render_template, request, redirect,
    url_for, session, flash
)
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime
from zoneinfo import ZoneInfo
import sqlite3

from database.db import get_db_connection, create_tables


app = Flask(__name__)
app.secret_key = "foodconnect_secret_key"

INDIA_TZ = ZoneInfo("Asia/Kolkata")


def india_now():
    return datetime.now(INDIA_TZ)


def india_now_for_form():
    return india_now().strftime("%Y-%m-%dT%H:%M")


def parse_availability(value):
    try:
        selected_time = datetime.fromisoformat(value)
        current_time = india_now().replace(tzinfo=None)

        if selected_time <= current_time:
            return None

        return selected_time
    except (ValueError, TypeError):
        return None


def get_current_user():
    if "user_id" not in session:
        return None

    connection = get_db_connection()
    user = connection.execute(
        "SELECT * FROM users WHERE user_id = ?",
        (session["user_id"],)
    ).fetchone()
    connection.close()

    return user


def donor_access():
    user = get_current_user()

    if user is None:
        return False

    return user["role"] in ("Donor", "Both")


@app.route("/")
def home():
    return render_template("index.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        role = request.form.get("role", "")

        if not name or not email or not password:
            flash("Please fill in all required fields.")
            return redirect(url_for("register"))

        if role not in ("Donor", "Receiver", "Both"):
            flash("Please select a valid role.")
            return redirect(url_for("register"))

        hashed_password = generate_password_hash(password)

        connection = get_db_connection()

        try:
            connection.execute("""
                INSERT INTO users (name, email, password, role)
                VALUES (?, ?, ?, ?)
            """, (name, email, hashed_password, role))

            connection.commit()
            flash("Registration successful. Please login.")

        except sqlite3.IntegrityError:
            flash("This email is already registered.")

        finally:
            connection.close()

        return redirect(url_for("login"))

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        connection = get_db_connection()

        user = connection.execute(
            "SELECT * FROM users WHERE email = ?",
            (email,)
        ).fetchone()

        if user:
            stored_password = user["password"]

            try:
                password_valid = check_password_hash(
                    stored_password, password
                )
            except (ValueError, TypeError):
                password_valid = False

            # Support accounts created before password hashing
            if not password_valid and stored_password == password:
                password_valid = True

                connection.execute("""
                    UPDATE users
                    SET password = ?
                    WHERE user_id = ?
                """, (
                    generate_password_hash(password),
                    user["user_id"]
                ))
                connection.commit()

            if password_valid:
                session.clear()
                session["user_id"] = user["user_id"]
                session["name"] = user["name"]
                session["role"] = user["role"]

                connection.close()
                return redirect(url_for("dashboard"))

        connection.close()
        flash("Invalid email or password.")

    return render_template("login.html")


@app.route("/dashboard")
def dashboard():
    if "user_id" not in session:
        return redirect(url_for("login"))

    return render_template("dashboard.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("home"))


@app.route("/add_food", methods=["GET", "POST"])
def add_food():
    if "user_id" not in session:
        return redirect(url_for("login"))

    if not donor_access():
        flash("Donor access is required.")
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        food_name = request.form.get("food_name", "").strip()
        quantity_text = request.form.get("quantity", "").strip()
        description = request.form.get("food_description", "").strip()
        pickup_location = request.form.get("pickup_location", "").strip()
        available_until_text = request.form.get("available_until", "")

        try:
            quantity = float(quantity_text)
            if quantity <= 0:
                raise ValueError
        except (ValueError, TypeError):
            flash("Please enter a valid quantity.")
            return redirect(url_for("add_food"))

        selected_time = parse_availability(available_until_text)

        if not all([food_name, pickup_location, selected_time]):
            flash("Please enter valid food details and availability time.")
            return redirect(url_for("add_food"))

        available_until = selected_time.strftime("%Y-%m-%dT%H:%M")
        expiry_date = selected_time.strftime("%Y-%m-%d")

        connection = get_db_connection()

        try:
            connection.execute("""
                INSERT INTO food_listings (
                    donor_id,
                    food_name,
                    quantity,
                    food_description,
                    pickup_location,
                    expiry_date,
                    status,
                    available_until
                )
                VALUES (?, ?, ?, ?, ?, ?, 'Available', ?)
            """, (
                session["user_id"],
                food_name,
                quantity,
                description,
                pickup_location,
                expiry_date,
                available_until
            ))

            connection.commit()
            flash("Food donation added successfully.")

        except sqlite3.Error as error:
            connection.rollback()
            connection.close()
            flash("Could not save donation: " + str(error))
            return redirect(url_for("add_food"))

        connection.close()

        # Go directly to My Donations after successful submission
        return redirect(url_for("my_donations"))

    return render_template(
        "add_food.html",
        now=india_now_for_form()
    )


@app.route("/my_donations")
def my_donations():
    if "user_id" not in session:
        return redirect(url_for("login"))

    if not donor_access():
        flash("Donor access is required.")
        return redirect(url_for("dashboard"))

    connection = get_db_connection()

    foods = connection.execute("""
        SELECT *
        FROM food_listings
        WHERE donor_id = ?
        ORDER BY food_id DESC
    """, (session["user_id"],)).fetchall()

    connection.close()

    return render_template(
        "my_donations.html",
        foods=foods
    )


@app.route("/edit_food/<int:food_id>", methods=["GET", "POST"])
def edit_food(food_id):
    if "user_id" not in session:
        return redirect(url_for("login"))

    if not donor_access():
        return redirect(url_for("dashboard"))

    connection = get_db_connection()

    food = connection.execute("""
        SELECT *
        FROM food_listings
        WHERE food_id = ? AND donor_id = ?
    """, (food_id, session["user_id"])).fetchone()

    if food is None:
        connection.close()
        flash("Donation not found.")
        return redirect(url_for("my_donations"))

    if request.method == "POST":
        food_name = request.form.get("food_name", "").strip()
        quantity_text = request.form.get("quantity", "").strip()
        description = request.form.get("food_description", "").strip()
        pickup_location = request.form.get("pickup_location", "").strip()
        available_until_text = request.form.get("available_until", "")

        try:
            quantity = float(quantity_text)
            if quantity <= 0:
                raise ValueError
        except (ValueError, TypeError):
            connection.close()
            flash("Please enter a valid quantity.")
            return redirect(url_for("edit_food", food_id=food_id))

        selected_time = parse_availability(available_until_text)

        if not all([food_name, pickup_location, selected_time]):
            connection.close()
            flash("Please enter valid food details and availability time.")
            return redirect(url_for("edit_food", food_id=food_id))

        available_until = selected_time.strftime("%Y-%m-%dT%H:%M")
        expiry_date = selected_time.strftime("%Y-%m-%d")

        connection.execute("""
            UPDATE food_listings
            SET food_name = ?,
                quantity = ?,
                food_description = ?,
                pickup_location = ?,
                expiry_date = ?,
                available_until = ?
            WHERE food_id = ? AND donor_id = ?
        """, (
            food_name,
            quantity,
            description,
            pickup_location,
            expiry_date,
            available_until,
            food_id,
            session["user_id"]
        ))

        connection.commit()
        connection.close()

        flash("Donation updated successfully.")
        return redirect(url_for("my_donations"))

    connection.close()

    return render_template(
        "edit_food.html",
        food=food,
        now=india_now_for_form()
    )


@app.route("/toggle_food_status/<int:food_id>", methods=["POST"])
def toggle_food_status(food_id):
    if "user_id" not in session:
        return redirect(url_for("login"))

    connection = get_db_connection()

    food = connection.execute("""
        SELECT status
        FROM food_listings
        WHERE food_id = ? AND donor_id = ?
    """, (food_id, session["user_id"])).fetchone()

    if food:
        new_status = (
            "Unavailable"
            if food["status"] == "Available"
            else "Available"
        )

        connection.execute("""
            UPDATE food_listings
            SET status = ?
            WHERE food_id = ? AND donor_id = ?
        """, (
            new_status,
            food_id,
            session["user_id"]
        ))

        connection.commit()

    connection.close()
    return redirect(url_for("my_donations"))


@app.route("/delete_food/<int:food_id>", methods=["POST"])
def delete_food(food_id):
    if "user_id" not in session:
        return redirect(url_for("login"))

    connection = get_db_connection()

    try:
        connection.execute("""
            DELETE FROM food_listings
            WHERE food_id = ? AND donor_id = ?
        """, (food_id, session["user_id"]))

        connection.commit()
        flash("Donation deleted successfully.")

    except sqlite3.IntegrityError:
        connection.rollback()
        flash("This donation has existing requests and cannot be deleted.")

    finally:
        connection.close()

    return redirect(url_for("my_donations"))


@app.route("/browse_food", methods=["GET"])
def browse_food():
    if "user_id" not in session:
        return redirect(url_for("login"))

    user = get_current_user()
    if user is None or user["role"] not in ("Receiver", "Both"):
        flash("Receiver access is required.")
        return redirect(url_for("dashboard"))

    search_name = request.args.get("food_name", "").strip()
    search_location = request.args.get("location", "").strip()

    current_time = india_now().strftime("%Y-%m-%dT%H:%M")

    query = """
        SELECT food_listings.*, users.name AS donor_name
        FROM food_listings
        JOIN users ON users.user_id = food_listings.donor_id
        WHERE food_listings.status = 'Available'
          AND COALESCE(
                food_listings.available_until,
                food_listings.expiry_date || 'T23:59'
              ) >= ?
    """
    parameters = [current_time]

    if search_name:
        query += " AND food_listings.food_name LIKE ?"
        parameters.append(f"%{search_name}%")

    if search_location:
        query += " AND food_listings.pickup_location LIKE ?"
        parameters.append(f"%{search_location}%")

    query += " ORDER BY food_listings.food_id DESC"

    connection = get_db_connection()
    foods = connection.execute(query, parameters).fetchall()
    connection.close()

    return render_template(
        "browse_food.html",
        foods=foods,
        search_name=search_name,
        search_location=search_location
    )


if __name__ == "__main__":
    create_tables()
    app.run(debug=True)
