from flask import (
    Flask, render_template, request, redirect,
    url_for, session, flash
)
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime
from zoneinfo import ZoneInfo
import sqlite3
import os
import uuid
from werkzeug.utils import secure_filename
from database.db import get_db_connection, create_tables


app = Flask(__name__)
app.secret_key = "foodconnect_secret_key"
UPLOAD_FOLDER = os.path.join(app.root_path, "static", "uploads")
ALLOWED_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}
MAX_IMAGE_SIZE = 5 * 1024 * 1024

app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
app.config["MAX_CONTENT_LENGTH"] = MAX_IMAGE_SIZE


def allowed_image(filename):
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS
    )


def save_food_image(file):
    if not file or not file.filename:
        return None

    if not allowed_image(file.filename):
        raise ValueError("Only JPG, JPEG, PNG and WEBP images are allowed.")

    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

    extension = secure_filename(file.filename).rsplit(".", 1)[1].lower()
    filename = f"{uuid.uuid4().hex}.{extension}"

    file.save(os.path.join(app.config["UPLOAD_FOLDER"], filename))
    return filename


def delete_food_image(filename):
    if not filename:
        return

    safe_name = os.path.basename(filename)
    image_path = os.path.join(app.config["UPLOAD_FOLDER"], safe_name)

    if os.path.isfile(image_path):
        os.remove(image_path)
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


def ensure_food_listing_columns():
    """Safely add required columns to an existing database."""
    connection = get_db_connection()

    try:
        columns = {
            row["name"]
            for row in connection.execute(
                "PRAGMA table_info(food_listings)"
            ).fetchall()
        }

        if "delivery_option" not in columns:
            connection.execute("""
                ALTER TABLE food_listings
                ADD COLUMN delivery_option TEXT DEFAULT 'Self Pickup'
            """)

        if "food_image" not in columns:
            connection.execute("""
                ALTER TABLE food_listings
                ADD COLUMN food_image TEXT
            """)

        connection.execute("""
            UPDATE food_listings
            SET delivery_option = 'Self Pickup'
            WHERE delivery_option IS NULL OR TRIM(delivery_option) = ''
        """)

        connection.commit()

    finally:
        connection.close()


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
    return user is not None and user["role"] in ("Donor", "Both")


def receiver_access():
    user = get_current_user()
    return user is not None and user["role"] in ("Receiver", "Both")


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

        connection = get_db_connection()
        try:
            connection.execute("""
                INSERT INTO users (name, email, password, role)
                VALUES (?, ?, ?, ?)
            """, (name, email, generate_password_hash(password), role))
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
            "SELECT * FROM users WHERE email = ?", (email,)
        ).fetchone()

        if user:
            stored_password = user["password"]
            try:
                password_valid = check_password_hash(stored_password, password)
            except (ValueError, TypeError):
                password_valid = False

            if not password_valid and stored_password == password:
                password_valid = True
                connection.execute(
                    "UPDATE users SET password = ? WHERE user_id = ?",
                    (generate_password_hash(password), user["user_id"])
                )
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
        delivery_option = request.form.get(
            "delivery_option", "Self Pickup"
        ).strip()
        available_until_text = request.form.get("available_until", "")

        try:
            quantity = float(quantity_text)
            if quantity <= 0:
                raise ValueError
        except (ValueError, TypeError):
            flash("Please enter a valid quantity.")
            return redirect(url_for("add_food"))

        selected_time = parse_availability(available_until_text)

        if delivery_option not in ("Self Pickup", "Donor Delivery"):
            flash("Please select a valid pickup or delivery option.")
            return redirect(url_for("add_food"))

        if not all([food_name, pickup_location, selected_time]):
            flash("Please enter valid food details and future availability time.")
            return redirect(url_for("add_food"))

        image_file = request.files.get("food_image")

        try:
            image_filename = save_food_image(image_file)
        except ValueError as error:
            flash(str(error))
            return redirect(url_for("add_food"))

        available_until = selected_time.strftime("%Y-%m-%dT%H:%M")
        expiry_date = selected_time.strftime("%Y-%m-%d")

        connection = get_db_connection()

        try:
            connection.execute("""
                INSERT INTO food_listings (
                    donor_id, food_name, quantity, food_description,
                    pickup_location, expiry_date, status, available_until,
                    delivery_option, food_image
                )
                VALUES (?, ?, ?, ?, ?, ?, 'Available', ?, ?, ?)
            """, (
                session["user_id"],
                food_name,
                quantity,
                description,
                pickup_location,
                expiry_date,
                available_until,
                delivery_option,
                image_filename
            ))

            connection.commit()
            flash("Food donation added successfully.")

        except sqlite3.Error as error:
            connection.rollback()

            if image_filename:
                delete_food_image(image_filename)

            flash("Could not save donation: " + str(error))
            return redirect(url_for("add_food"))

        finally:
            connection.close()

        return redirect(url_for("my_donations"))

    return render_template("add_food.html", now=india_now_for_form())

@app.route("/my_donations")
def my_donations():
    if "user_id" not in session:
        return redirect(url_for("login"))
    if not donor_access():
        flash("Donor access is required.")
        return redirect(url_for("dashboard"))

    connection = get_db_connection()
    now_text = india_now().strftime("%Y-%m-%dT%H:%M")
    foods = connection.execute("""
        SELECT *,
               CASE
                   WHEN status = 'Available'
                        AND COALESCE(available_until, expiry_date || 'T23:59') < ?
                   THEN 'Expired'
                   ELSE status
               END AS display_status
        FROM food_listings
        WHERE donor_id = ?
        ORDER BY food_id DESC
    """, (now_text, session["user_id"])).fetchall()

    # Summary counts are calculated from the same status logic shown in the list.
    summary = {
        "total": len(foods),
        "available": sum(1 for food in foods if food["display_status"] == "Available"),
        "expired": sum(1 for food in foods if food["display_status"] == "Expired"),
        "unavailable": sum(1 for food in foods if food["display_status"] == "Unavailable")
    }
    connection.close()
    return render_template("my_donations.html", foods=foods, summary=summary)


@app.route("/edit_food/<int:food_id>", methods=["GET", "POST"])
def edit_food(food_id):
    if "user_id" not in session:
        return redirect(url_for("login"))

    if not donor_access():
        return redirect(url_for("dashboard"))

    connection = get_db_connection()

    food = connection.execute("""
        SELECT * FROM food_listings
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
        delivery_option = request.form.get(
            "delivery_option", "Self Pickup"
        ).strip()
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

        if delivery_option not in ("Self Pickup", "Donor Delivery"):
            connection.close()
            flash("Please select a valid pickup or delivery option.")
            return redirect(url_for("edit_food", food_id=food_id))

        if not all([food_name, pickup_location, selected_time]):
            connection.close()
            flash("Please enter valid food details and availability time.")
            return redirect(url_for("edit_food", food_id=food_id))

        old_image = food["food_image"] if "food_image" in food.keys() else None
        new_image = None

        try:
            new_image = save_food_image(request.files.get("food_image"))
        except ValueError as error:
            connection.close()
            flash(str(error))
            return redirect(url_for("edit_food", food_id=food_id))

        image_to_save = new_image if new_image else old_image

        try:
            connection.execute("""
                UPDATE food_listings
                SET food_name = ?, quantity = ?, food_description = ?,
                    pickup_location = ?, expiry_date = ?,
                    available_until = ?, delivery_option = ?,
                    food_image = ?
                WHERE food_id = ? AND donor_id = ?
            """, (
                food_name,
                quantity,
                description,
                pickup_location,
                selected_time.strftime("%Y-%m-%d"),
                selected_time.strftime("%Y-%m-%dT%H:%M"),
                delivery_option,
                image_to_save,
                food_id,
                session["user_id"]
            ))

            connection.commit()

            if new_image and old_image:
                delete_food_image(old_image)

            flash("Donation updated successfully.")

        except sqlite3.Error as error:
            connection.rollback()

            if new_image:
                delete_food_image(new_image)

            flash("Could not update donation: " + str(error))

        finally:
            connection.close()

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
        SELECT status FROM food_listings
        WHERE food_id = ? AND donor_id = ?
    """, (food_id, session["user_id"])).fetchone()
    if food:
        new_status = "Unavailable" if food["status"] == "Available" else "Available"
        connection.execute("""
            UPDATE food_listings SET status = ?
            WHERE food_id = ? AND donor_id = ?
        """, (new_status, food_id, session["user_id"]))
        connection.commit()
    connection.close()
    return redirect(url_for("my_donations"))


@app.route("/delete_food/<int:food_id>", methods=["POST"])
def delete_food(food_id):
    if "user_id" not in session:
        return redirect(url_for("login"))

    connection = get_db_connection()

    try:
        food = connection.execute("""
            SELECT food_image FROM food_listings
            WHERE food_id = ? AND donor_id = ?
        """, (food_id, session["user_id"])).fetchone()

        if food is None:
            flash("Donation not found.")
            return redirect(url_for("my_donations"))

        connection.execute("""
            DELETE FROM food_listings
            WHERE food_id = ? AND donor_id = ?
        """, (food_id, session["user_id"]))

        connection.commit()

        if food["food_image"]:
            delete_food_image(food["food_image"])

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
    if not receiver_access():
        flash("Receiver access is required.")
        return redirect(url_for("dashboard"))

    search_name = request.args.get("food_name", "").strip()
    search_location = request.args.get("location", "").strip()
    now_text = india_now().strftime("%Y-%m-%dT%H:%M")

    query = """
        SELECT food_listings.*, users.name AS donor_name
        FROM food_listings
        JOIN users ON users.user_id = food_listings.donor_id
        WHERE food_listings.status = 'Available'
          AND food_listings.quantity > 0
          AND COALESCE(food_listings.available_until,
                       food_listings.expiry_date || 'T23:59') >= ?
    """
    params = [now_text]
    if search_name:
        query += " AND food_listings.food_name LIKE ?"
        params.append(f"%{search_name}%")
    if search_location:
        query += " AND food_listings.pickup_location LIKE ?"
        params.append(f"%{search_location}%")
    query += " ORDER BY food_listings.food_id DESC"

    connection = get_db_connection()
    foods = connection.execute(query, params).fetchall()
    connection.close()
    return render_template(
        "browse_food.html",
        foods=foods,
        search_name=search_name,
        search_location=search_location
    )


@app.route("/request_food/<int:food_id>", methods=["POST"])
def request_food(food_id):
    if "user_id" not in session:
        return redirect(url_for("login"))
    if not receiver_access():
        flash("Receiver access is required.")
        return redirect(url_for("dashboard"))

    try:
        requested_quantity = float(request.form.get("requested_quantity", ""))
        if requested_quantity <= 0:
            raise ValueError
    except (ValueError, TypeError):
        flash("Enter a valid requested quantity.")
        return redirect(url_for("browse_food"))

    connection = get_db_connection()
    food = connection.execute("""
        SELECT * FROM food_listings
        WHERE food_id = ? AND status = 'Available'
          AND quantity > 0
          AND COALESCE(available_until, expiry_date || 'T23:59') >= ?
    """, (food_id, india_now().strftime("%Y-%m-%dT%H:%M"))).fetchone()

    if food is None:
        connection.close()
        flash("This food donation is no longer available.")
        return redirect(url_for("browse_food"))

    if food["donor_id"] == session["user_id"]:
        connection.close()
        flash("You cannot request your own donation.")
        return redirect(url_for("browse_food"))

    if requested_quantity > float(food["quantity"]):
        connection.close()
        flash("Requested quantity exceeds the available quantity.")
        return redirect(url_for("browse_food"))

    try:
        connection.execute("""
            INSERT INTO food_requests
                (food_id, receiver_id, requested_quantity, request_status)
            VALUES (?, ?, ?, 'Pending')
        """, (food_id, session["user_id"], requested_quantity))
        connection.commit()
        flash("Food request sent to the donor.")
    except sqlite3.Error as error:
        connection.rollback()
        flash("Could not submit request: " + str(error))
    finally:
        connection.close()
    return redirect(url_for("my_requests"))



@app.route("/my_requests")
def my_requests():
    if "user_id" not in session:
        return redirect(url_for("login"))

    if not receiver_access():
        flash("Receiver access is required.")
        return redirect(url_for("dashboard"))

    connection = get_db_connection()

    requests_list = connection.execute("""
        SELECT fr.*, fl.food_name, fl.food_image,
               fl.pickup_location, fl.delivery_option,
               u.name AS donor_name
        FROM food_requests fr
        JOIN food_listings fl ON fl.food_id = fr.food_id
        JOIN users u ON u.user_id = fl.donor_id
        WHERE fr.receiver_id = ?
        ORDER BY fr.request_id DESC
    """, (session["user_id"],)).fetchall()

    connection.close()

    return render_template(
        "my_requests.html",
        requests_list=requests_list
    )

@app.route("/manage_requests")
def manage_requests():
    if "user_id" not in session:
        return redirect(url_for("login"))
    if not donor_access():
        flash("Donor access is required.")
        return redirect(url_for("dashboard"))

    connection = get_db_connection()
    requests_list = connection.execute("""
        SELECT fr.*, fl.food_name, fl.quantity AS available_quantity,
               fl.status AS food_status, fl.delivery_option,
               u.name AS receiver_name
        FROM food_requests fr
        JOIN food_listings fl ON fl.food_id = fr.food_id
        JOIN users u ON u.user_id = fr.receiver_id
        WHERE fl.donor_id = ?
        ORDER BY CASE fr.request_status WHEN 'Pending' THEN 0 ELSE 1 END,
                 fr.request_id DESC
    """, (session["user_id"],)).fetchall()
    connection.close()
    return render_template("manage_requests.html", requests_list=requests_list)


@app.route("/update_request/<int:request_id>/<action>", methods=["POST"])
def update_request(request_id, action):
    if "user_id" not in session:
        return redirect(url_for("login"))
    if not donor_access():
        flash("Donor access is required.")
        return redirect(url_for("dashboard"))
    if action not in ("approve", "reject"):
        flash("Invalid request action.")
        return redirect(url_for("manage_requests"))

    connection = get_db_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        req = connection.execute("""
            SELECT fr.request_id, fr.food_id, fr.requested_quantity,
                   fr.request_status, fl.quantity, fl.status,
                   fl.available_until, fl.expiry_date
            FROM food_requests fr
            JOIN food_listings fl ON fl.food_id = fr.food_id
            WHERE fr.request_id = ? AND fl.donor_id = ?
        """, (request_id, session["user_id"])).fetchone()

        if req is None:
            connection.rollback()
            flash("Request not found.")
        elif req["request_status"] != "Pending":
            connection.rollback()
            flash("This request has already been processed.")
        elif action == "reject":
            connection.execute("""
                UPDATE food_requests SET request_status = 'Rejected'
                WHERE request_id = ?
            """, (request_id,))
            connection.commit()
            flash("Request rejected.")
        else:
            available_until = req["available_until"] or (req["expiry_date"] + "T23:59")
            if req["status"] != "Available" or available_until < india_now().strftime("%Y-%m-%dT%H:%M"):
                connection.rollback()
                flash("This donation is no longer available.")
            elif float(req["requested_quantity"]) > float(req["quantity"]):
                connection.rollback()
                flash("Not enough quantity remains to approve this request.")
            else:
                remaining = float(req["quantity"]) - float(req["requested_quantity"])
                if remaining <= 0:
                    connection.execute("""
                        UPDATE food_listings SET status = 'Unavailable'
                        WHERE food_id = ?
                    """, (req["food_id"],))
                else:
                    connection.execute("""
                        UPDATE food_listings SET quantity = ?, status = 'Available'
                        WHERE food_id = ?
                    """, (remaining, req["food_id"]))
                connection.execute("""
                    UPDATE food_requests SET request_status = 'Approved'
                    WHERE request_id = ?
                """, (request_id,))
                connection.commit()
                flash("Request approved. Complete the handover after delivery or pickup.")
    except sqlite3.Error as error:
        connection.rollback()
        flash("Could not update request: " + str(error))
    finally:
        connection.close()
    return redirect(url_for("manage_requests"))


@app.route("/confirm_handover/<int:request_id>/<action>", methods=["POST"])
def confirm_handover(request_id, action):
    """Two-party handover confirmation for donor delivery and receiver pickup."""
    if "user_id" not in session:
        return redirect(url_for("login"))

    allowed_actions = (
        "mark_delivered", "confirm_received",
        "mark_collected", "confirm_handover"
    )
    if action not in allowed_actions:
        flash("Invalid handover action.")
        return redirect(url_for("dashboard"))

    connection = get_db_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        req = connection.execute("""
            SELECT fr.request_id, fr.request_status, fr.receiver_id,
                   fl.donor_id, fl.delivery_option
            FROM food_requests fr
            JOIN food_listings fl ON fl.food_id = fr.food_id
            WHERE fr.request_id = ?
        """, (request_id,)).fetchone()

        if req is None:
            connection.rollback()
            flash("Request not found.")
        else:
            user_id = session["user_id"]
            role = session.get("role")
            current_status = req["request_status"]
            handover = req["delivery_option"] or "Self Pickup"
            new_status = None
            message = None

            if action == "mark_delivered":
                if user_id == req["donor_id"] and role in ("Donor", "Both") and handover == "Donor Delivery" and current_status == "Approved":
                    new_status = "Delivered"
                    message = "Delivery marked. Waiting for receiver confirmation."
            elif action == "confirm_received":
                if user_id == req["receiver_id"] and role in ("Receiver", "Both") and handover == "Donor Delivery" and current_status == "Delivered":
                    new_status = "Completed"
                    message = "Receipt confirmed. Request completed."
            elif action == "mark_collected":
                if user_id == req["receiver_id"] and role in ("Receiver", "Both") and handover == "Self Pickup" and current_status == "Approved":
                    new_status = "Collected"
                    message = "Pickup marked. Waiting for donor handover confirmation."
            elif action == "confirm_handover":
                if user_id == req["donor_id"] and role in ("Donor", "Both") and handover == "Self Pickup" and current_status == "Collected":
                    new_status = "Completed"
                    message = "Handover confirmed. Request completed."

            if new_status:
                connection.execute("""
                    UPDATE food_requests
                    SET request_status = ?
                    WHERE request_id = ?
                """, (new_status, request_id))
                connection.commit()
                flash(message)
            else:
                connection.rollback()
                flash("This confirmation is not available for your account or the current request status.")
    except sqlite3.Error as error:
        connection.rollback()
        flash("Could not confirm handover: " + str(error))
    finally:
        connection.close()

    if session.get("role") in ("Donor", "Both"):
        return redirect(url_for("manage_requests"))
    return redirect(url_for("my_requests"))


if __name__ == "__main__":
    create_tables()
    ensure_food_listing_columns()
    app.run(debug=True)
