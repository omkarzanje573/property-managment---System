from flask import Flask, request, jsonify, render_template, session, redirect, abort
from flask_sqlalchemy import SQLAlchemy
from flask_cors import CORS
from datetime import datetime
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
import os
import hmac
from difflib import SequenceMatcher
import re
from uuid import uuid4
from dotenv import load_dotenv
from sqlalchemy import or_


# =========================================================
# LOAD ENVIRONMENT VARIABLES
# =========================================================

load_dotenv()


# =========================================================
# FLASK APP CONFIGURATION
# =========================================================

app = Flask(__name__, template_folder="templates")

CORS(app)

# SECRET KEY FOR SESSION
app.config["SECRET_KEY"] = os.environ.get(
    "SECRET_KEY",
    "dev-only-change-this-secret-key"
)

app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = (
    os.environ.get("COOKIE_SECURE", "0") == "1"
)


# =========================================================
# DATABASE CONFIGURATION
# =========================================================

database_url = os.environ.get(
    "DATABASE_URL",
    "postgresql://postgres:omkar@localhost:5432/omkar"
)

if database_url.startswith("postgres://"):
    database_url = database_url.replace(
        "postgres://",
        "postgresql://",
        1
    )

app.config["SQLALCHEMY_DATABASE_URI"] = database_url
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False


# =========================================================
# FILE UPLOAD CONFIGURATION
# =========================================================

app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024

UPLOAD_FOLDER = os.path.join(
    app.root_path,
    "static",
    "uploads"
)

app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER

os.makedirs(UPLOAD_FOLDER, exist_ok=True)

ALLOWED_IMAGE_EXTENSIONS = {
    "jpg",
    "jpeg",
    "png",
    "webp",
    "gif"
}


# =========================================================
# DATABASE
# =========================================================

db = SQLAlchemy(app)


# =========================================================
# HELPER FUNCTIONS
# =========================================================

def fuzzy_match(query_word, text, threshold=0.75):

    text_words = text.lower().split()

    for word in text_words:

        ratio = SequenceMatcher(
            None,
            query_word.lower(),
            word
        ).ratio()

        if ratio >= threshold:
            return True

    return False


# =========================================================
# PRICE PARSER
# =========================================================

def parse_price(query):

    min_price = None
    max_price = None

    def to_rupees(val, unit):

        val = float(val)
        unit = unit.lower()

        if "crore" in unit or "cr" in unit:
            return int(val * 10_000_000)

        if "lakh" in unit or "lac" in unit or unit == "l":
            return int(val * 100_000)

        return int(val)

    range_match = re.search(
        r'(\d+(?:\.\d+)?)\s*(?:to|-)\s*'
        r'(\d+(?:\.\d+)?)\s*'
        r'(lakh|lac|crore|cr|l)',
        query,
        re.IGNORECASE
    )

    if range_match:

        return (
            to_rupees(
                range_match.group(1),
                range_match.group(3)
            ),

            to_rupees(
                range_match.group(2),
                range_match.group(3)
            )
        )

    under = re.search(
        r'(under|below|less than|upto|up to)\s*'
        r'(\d+(?:\.\d+)?)\s*'
        r'(lakh|lac|crore|cr|l)',
        query,
        re.IGNORECASE
    )

    if under:

        return (
            None,
            to_rupees(
                under.group(2),
                under.group(3)
            )
        )

    above = re.search(
        r'(above|over|more than)\s*'
        r'(\d+(?:\.\d+)?)\s*'
        r'(lakh|lac|crore|cr|l)',
        query,
        re.IGNORECASE
    )

    if above:

        return (
            to_rupees(
                above.group(2),
                above.group(3)
            ),
            None
        )

    return None, None


# =========================================================
# AREA PARSER
# =========================================================

def parse_area(query):

    min_area = None
    max_area = None

    area_value = (
        r'(\d+(?:\.\d+)?)\s*'
        r'(?:sq\.?\s*ft|sqft|square\s*feet|feet|ft)'
    )

    under = re.search(
        r'(?:under|below|less than)\s*' + area_value,
        query,
        re.IGNORECASE
    )

    if under:
        max_area = int(float(under.group(1)))

    above = re.search(
        r'(above|over|more than)\s*' + area_value,
        query,
        re.IGNORECASE
    )

    if above:
        min_area = int(float(above.group(2)))

    return min_area, max_area


# =========================================================
# PROPERTY TYPE PARSER
# =========================================================

def parse_property_type(query):

    types = {

        "apartment": [
            "flat",
            "apartment",
            "bhk"
        ],

        "house": [
            "house",
            "bungalow"
        ],

        "villa": [
            "villa"
        ],

        "plot": [
            "plot",
            "land"
        ],

        "commercial": [
            "office",
            "shop"
        ]
    }

    query = query.lower()

    for property_type, keywords in types.items():

        for keyword in keywords:

            if keyword in query:
                return property_type

    return None


# =========================================================
# CURRENT USER
# =========================================================

def current_user():

    user_id = session.get("user_id")

    return User.query.get(user_id) if user_id else None


# =========================================================
# ROLE CHECK
# =========================================================

def require_role(*roles):

    user = current_user()

    if not user or user.role not in roles:
        abort(403)

    return user


# =========================================================
# API REQUEST CHECK
# =========================================================

def is_api_request():

    return (
        request.is_json
        or request.accept_mimetypes.best == "application/json"
    )


# =========================================================
# JSON OR REDIRECT
# =========================================================

def json_or_redirect(message, location, status=200):

    if is_api_request():

        return jsonify({
            "message": message
        }), status

    return redirect(location)


# =========================================================
# PASSWORD VERIFICATION
# =========================================================

def verify_password(user, password):

    if not user or not user.password or not password:
        return False

    if not user.password.startswith(
        (
            "scrypt:",
            "pbkdf2:",
            "argon2:"
        )
    ):

        return hmac.compare_digest(
            user.password,
            password
        )

    try:

        return check_password_hash(
            user.password,
            password
        )

    except (TypeError, ValueError):

        return False


# =========================================================
# DATABASE MODELS
# =========================================================

class User(db.Model):

    __tablename__ = "users"

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    name = db.Column(
        db.String(100)
    )

    email = db.Column(
        db.String(100),
        unique=True
    )

    phone = db.Column(
        db.String(15)
    )

    password = db.Column(
        db.String(200)
    )

    role = db.Column(
        db.String(20)
    )

    created_at = db.Column(
        db.DateTime,
        default=datetime.utcnow
    )


class Property(db.Model):

    __tablename__ = "properties"

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    title = db.Column(
        db.String(200)
    )

    city = db.Column(
        db.String(100)
    )

    address = db.Column(
        db.String(200)
    )

    price = db.Column(
        db.Integer
    )

    property_type = db.Column(
        db.String(50)
    )

    area = db.Column(
        db.Integer
    )

    seller_name = db.Column(
        db.String(100)
    )

    seller_contact = db.Column(
        db.String(20)
    )

    image = db.Column(
        db.String(200)
    )

    verified = db.Column(
        db.Boolean,
        default=False
    )

    owner_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id")
    )

    status = db.Column(
        db.String(50),
        default="available"
    )

    created_at = db.Column(
        db.DateTime,
        default=datetime.utcnow
    )


class Booking(db.Model):

    __tablename__ = "bookings"

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=False
    )

    property_id = db.Column(
        db.Integer,
        db.ForeignKey("properties.id"),
        nullable=False
    )

    booking_date = db.Column(
        db.DateTime,
        default=datetime.utcnow
    )


class Message(db.Model):

    __tablename__ = "messages"

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    property_id = db.Column(
        db.Integer,
        db.ForeignKey("properties.id")
    )

    sender_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id")
    )

    receiver_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id")
    )

    text = db.Column(
        db.String(500)
    )

    created_at = db.Column(
        db.DateTime,
        default=datetime.utcnow
    )

class Feedback(db.Model):
    
    __tablename__ = "feedbacks"
    
    id = db.Column(
        db.Integer, 
        primary_key=True
    )
    
    user_id = db.Column(
        db.Integer, 
        db.ForeignKey("users.id")
    )
    
    message = db.Column(
        db.Text, 
        nullable=False
    )
    
    created_at = db.Column(
        db.DateTime, 
        default=datetime.utcnow
    )


# =========================================================
# AUTOMATIC ADMIN CREATION
# =========================================================

def create_default_admin():

    admin_email = "omkarzanje573@gmail.com"
    admin_password = "123456789"

    admin = User.query.filter_by(
        email=admin_email
    ).first()

    if admin:

        admin.name = "Omkar Zanje"
        admin.role = "admin"

        if not admin.password.startswith(
            (
                "scrypt:",
                "pbkdf2:",
                "argon2:"
            )
        ):

            admin.password = generate_password_hash(
                admin_password
            )

        db.session.commit()

        print("======================================")
        print("✅ ESTATEAXIS ADMIN ACCOUNT READY")
        print(f"Email: {admin_email}")
        print("======================================")

        return

    admin = User(
        name="Omkar Zanje",
        email=admin_email,
        phone="0000000000",
        password=generate_password_hash(
            admin_password
        ),
        role="admin"
    )

    db.session.add(admin)
    db.session.commit()

    print("======================================")
    print("✅ ESTATEAXIS ADMIN CREATED")
    print(f"Email: {admin_email}")
    print("Password: 123456789")
    print("Role: admin")
    print("======================================")


# =========================================================
# HOME ROUTE
# =========================================================

@app.route("/")
def home():

    if not session.get("user_id"):
        return redirect("/register")

    property_visibility = [
        Property.verified.is_(True)
    ]

    property_visibility.append(
        Property.owner_id == session["user_id"]
    )

    properties = Property.query.filter(

        Property.status == "available",

        or_(*property_visibility)

    ).order_by(
        Property.created_at.desc()
    ).all()

    return render_template(
        "index.html",
        properties=properties
    )


# =========================================================
# ADMIN PAGE
# =========================================================

@app.route("/admin")
def admin():

    require_role("admin")

    stats = {
        "total_users": User.query.count(),
        "total_properties": Property.query.count(),
        "verified": Property.query.filter_by(verified=True).count(),
        "total_bookings": Booking.query.count(),
        "total_feedbacks": Feedback.query.count()
    }

    properties = Property.query.order_by(
        Property.id.desc()
    ).all()

    users = User.query.order_by(
        User.id.desc()
    ).all()

    # Fetch feedbacks and pair them with user details
    feedbacks_raw = Feedback.query.order_by(Feedback.created_at.desc()).all()
    feedbacks = []
    
    for f in feedbacks_raw:
        u = User.query.get(f.user_id)
        feedbacks.append({
            "id": f.id,
            "user_name": u.name if u else "Deleted User",
            "user_email": u.email if u else "N/A",
            "message": f.message,
            "created_at": f.created_at.strftime("%d %b %Y")
        })

    return render_template(
        "admin.html",
        stats=stats,
        properties=properties,
        users=users,
        feedbacks=feedbacks
    )


# =========================================================
# LOGIN PAGE
# =========================================================

@app.route("/login")
def login_page():
    return render_template("login.html")


# =========================================================
# LOGOUT
# =========================================================

@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")


# =========================================================
# SUBMIT FEEDBACK AND LOGOUT
# =========================================================

@app.route("/submit-feedback", methods=["POST"])
def submit_feedback():
    
    message = request.form.get("message", "").strip()
    user_id = session.get("user_id")

    if user_id and message:
        feedback = Feedback(
            user_id=user_id,
            message=message
        )
        db.session.add(feedback)
        db.session.commit()

    session.clear()
    return redirect("/")


# =========================================================
# ABOUT US PAGE
# =========================================================

@app.route("/about", methods=["GET"])
def about_page():
    return render_template("about.html")


# =========================================================
# ADD PROPERTY PAGE
# =========================================================

@app.route("/add_property")
def add_property_page():

    if session.get("role") in {"seller", "admin"}:
        return render_template("add_property.html")

    if "user_id" not in session:
        return redirect("/login")

    return ("Access denied", 403)


# =========================================================
# REGISTER PAGE
# =========================================================

@app.route("/register", methods=["GET"])
def register_page():
    return render_template("register.html")


# =========================================================
# MAP PAGE
# =========================================================

@app.route("/map")
def map_page():
    return render_template("map.html")


# =========================================================
# BUY PROPERTY PAGE
# =========================================================

@app.route("/buy/<int:id>")
def buy(id):
    property = db.get_or_404(Property, id)
    return render_template("buy.html", p=property)


# =========================================================
# ADMIN STATS API
# =========================================================

@app.route("/api/admin/stats")
def admin_stats():

    require_role("admin")

    return jsonify({
        "total_users": User.query.count(),
        "total_properties": Property.query.count(),
        "verified": Property.query.filter_by(verified=True).count(),
        "available": Property.query.filter_by(status="available").count(),
        "booked": Property.query.filter_by(status="booked").count(),
        "total_bookings": Booking.query.count(),
        "total_messages": Message.query.count()
    })


# =========================================================
# ADMIN USERS API
# =========================================================

@app.route("/api/admin/users")
def get_users():

    require_role("admin")
    users = User.query.all()

    return jsonify([{
        "id": u.id,
        "name": u.name,
        "email": u.email,
        "phone": u.phone,
        "role": u.role,
        "created_at": u.created_at.strftime("%d %b %Y")
    } for u in users])


# =========================================================
# ADMIN PROPERTIES API
# =========================================================

@app.route("/api/admin/properties")
def admin_properties():

    require_role("admin")
    properties = Property.query.all()

    return jsonify([{
        "id": p.id,
        "title": p.title,
        "city": p.city,
        "address": p.address,
        "price": p.price,
        "type": p.property_type,
        "area": p.area,
        "status": p.status,
        "seller_name": p.seller_name,
        "seller_contact": p.seller_contact,
        "verified": p.verified,
        "created_at": p.created_at.strftime("%d %b %Y")
    } for p in properties])


# =========================================================
# VERIFY PROPERTY
# =========================================================

@app.route("/api/admin/verify/<int:id>", methods=["POST"])
def verify_property(id):

    require_role("admin")
    prop = db.session.get(Property, id)

    if not prop:
        return jsonify({"message": "Not found"}), 404

    prop.verified = True
    db.session.commit()

    return json_or_redirect("Verified", "/admin")


# =========================================================
# DELETE PROPERTY
# =========================================================

@app.route("/api/admin/delete-property/<int:id>", methods=["POST", "DELETE"])
def delete_property(id):

    require_role("admin")
    prop = db.session.get(Property, id)

    if not prop:
        return jsonify({"message": "Not found"}), 404

    Message.query.filter_by(property_id=id).delete()
    Booking.query.filter_by(property_id=id).delete()
    
    db.session.delete(prop)
    db.session.commit()

    return json_or_redirect("Deleted", "/admin")


# =========================================================
# GET ALL VERIFIED PROPERTIES
# =========================================================

@app.route("/api/properties", methods=["GET"])
def get_properties():

    properties = Property.query.filter_by(
        verified=True,
        status="available"
    ).all()

    result = []
    for p in properties:
        result.append({
            "id": p.id,
            "title": p.title,
            "city": p.city,
            "address": p.address,
            "price": p.price,
            "type": p.property_type,
            "area": p.area,
            "status": p.status,
            "seller_name": p.seller_name,
            "seller_contact": p.seller_contact,
            "verified": p.verified,
            "image": p.image
        })

    return jsonify(result)


# =========================================================
# SEARCH PROPERTY
# =========================================================

@app.route("/search", methods=["POST"])
def search():

    query = request.form.get("query", "").strip()

    if not query:
        return redirect("/")

    search_text = f"%{query}%"

    properties = Property.query.filter(
        Property.verified == True,
        or_(
            Property.title.ilike(search_text),
            Property.address.ilike(search_text),
            Property.city.ilike(search_text),
            Property.property_type.ilike(search_text),
            Property.seller_name.ilike(search_text)
        )
    ).all()

    return render_template(
        "index.html",
        properties=properties
    )


# =========================================================
# USER REGISTRATION
# =========================================================

@app.route("/api/register", methods=["POST"])
def register():

    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip().lower()
    phone = request.form.get("phone", "").strip()
    password = request.form.get("password", "")
    role = request.form.get("role", "user")

    if (not name or not email or "@" not in email or len(password) < 8 or role not in {"user", "seller"}):
        return ("Please provide valid details. Password must be at least 8 characters.", 400)

    if User.query.filter_by(email=email).first():
        return ("An account with that email already exists.", 409)

    user = User(
        name=name,
        email=email,
        phone=phone,
        password=generate_password_hash(password),
        role=role
    )

    db.session.add(user)
    db.session.commit()

    return redirect("/login")


# =========================================================
# BOOK PROPERTY
# =========================================================

@app.route("/book/<int:id>", methods=["POST"])
def book_property_html(id):

    if "user_id" not in session:
        return redirect("/login")

    property = db.session.get(Property, id)

    if (not property or not property.verified or property.status != "available"):
        return ("This property is not available for booking.", 409)

    if property.owner_id == session["user_id"]:
        return ("You cannot book your own property.", 400)

    if Booking.query.filter_by(user_id=session["user_id"], property_id=id).first():
        return redirect("/")

    booking = Booking(
        user_id=session["user_id"],
        property_id=id
    )

    db.session.add(booking)
    property.status = "booked"
    db.session.commit()

    return redirect("/")


# =========================================================
# LOGIN
# =========================================================

@app.route("/login", methods=["POST"])
def login():

    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password")

    user = User.query.filter_by(email=email).first()

    if user and verify_password(user, password):

        if not user.password.startswith(("scrypt:", "pbkdf2:", "argon2:")):
            user.password = generate_password_hash(password)
            db.session.commit()

        session["user_id"] = user.id
        session["role"] = user.role

        if user.role == "admin":
            return redirect("/admin")
        elif user.role == "seller":
            return redirect("/add_property")
        else:
            return redirect("/")

    if not user:
        error = "No account was found for this email. Create an account first."
    else:
        error = "The password is incorrect. Please try again."

    return render_template("login.html", error=error), 401


# =========================================================
# ADD PROPERTY
# =========================================================

@app.route("/api/properties", methods=["POST"])
def add_property():

    if session.get("role") not in {"seller", "admin"}:
        return jsonify({"message": "Login required"}), 401

    try:
        title = request.form.get("title", "").strip()
        seller_name = request.form.get("seller_name", "").strip()
        seller_contact = request.form.get("seller_contact", "").strip()
        city = request.form.get("city", "").strip()
        address = request.form.get("address", "").strip()
        price = int(request.form.get("price", "0"))
        property_type = request.form.get("type")
        area = int(request.form.get("area", "0"))

        if not all([title, seller_name, seller_contact, city, address, property_type]):
            return jsonify({"error": "All property fields are required"}), 400

        if price <= 0 or area <= 0:
            return jsonify({"error": "Price and area must be positive"}), 400

        image_file = request.files.get("image")
        filename = None

        if image_file and image_file.filename != "":
            original_name = secure_filename(image_file.filename)
            extension = (original_name.rsplit(".", 1)[-1].lower() if "." in original_name else "")

            if extension not in ALLOWED_IMAGE_EXTENSIONS:
                return jsonify({"error": "Unsupported image type"}), 400

            filename = f"{uuid4().hex}.{extension}"
            image_path = os.path.join(app.config["UPLOAD_FOLDER"], filename)
            image_file.save(image_path)

        new_property = Property(
            title=title,
            city=city,
            address=address,
            price=price,
            property_type=property_type,
            area=area,
            seller_name=seller_name,
            seller_contact=seller_contact,
            verified=(session.get("role") == "admin"),
            image=filename,
            owner_id=session["user_id"]
        )

        db.session.add(new_property)
        db.session.commit()

        return json_or_redirect("Property added successfully", "/", 201)

    except ValueError:
        db.session.rollback()
        return jsonify({"error": "Price and area must be valid numbers"}), 400
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": str(e)}), 500


# =========================================================
# SEND MESSAGE
# =========================================================

@app.route("/api/message", methods=["POST"])
def send_message():

    if "user_id" not in session:
        return jsonify({"message": "Login required"}), 401

    data = request.get_json(silent=True) or {}
    property = db.session.get(Property, data.get("property_id"))

    try:
        receiver_id = int(data.get("receiver_id"))
    except (TypeError, ValueError):
        receiver_id = None

    text = str(data.get("text", "")).strip()

    if not property or not receiver_id or not text or len(text) > 500:
        return jsonify({"message": "Invalid message"}), 400

    if not User.query.get(receiver_id):
        return jsonify({"message": "Receiver not found"}), 404

    if receiver_id == session["user_id"]:
        return jsonify({"message": "You cannot message yourself"}), 400

    new_msg = Message(
        property_id=data.get("property_id"),
        sender_id=session["user_id"],
        receiver_id=receiver_id,
        text=text
    )

    db.session.add(new_msg)
    db.session.commit()

    return jsonify({"message": "Message sent"})


# =========================================================
# GET MESSAGES
# =========================================================

@app.route("/api/messages/<int:property_id>")
def get_messages(property_id):

    if "user_id" not in session:
        return jsonify({"message": "Login required"}), 401

    property = db.session.get(Property, property_id)
    user_id = session["user_id"]

    if not property:
        return jsonify({"message": "Property not found"}), 404

    if (property.owner_id != user_id and not Message.query.filter(
            Message.property_id == property_id,
            ((Message.sender_id == user_id) | (Message.receiver_id == user_id))
        ).first()):
        return jsonify({"message": "Unauthorized"}), 403

    messages = Message.query.filter_by(
        property_id=property_id
    ).order_by(Message.created_at).all()

    result = []
    for m in messages:
        result.append({
            "sender_id": m.sender_id,
            "receiver_id": m.receiver_id,
            "text": m.text,
            "time": m.created_at.isoformat()
        })

    return jsonify(result)


# =========================================================
# RUN SERVER
# =========================================================

if __name__ == "__main__":

    with app.app_context():
        db.create_all()
        create_default_admin()

    print("\n======================================")
    print("       ESTATEAXIS SERVER")
    print("======================================")
    print("Admin: omkarzanje573@gmail.com")
    print("Admin page: http://127.0.0.1:5000/admin")
    print("======================================\n")

    app.run(debug=True)