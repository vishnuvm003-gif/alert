from flask import Flask, request, jsonify
from flask_sqlalchemy import SQLAlchemy
from flask_jwt_extended import (
    JWTManager, create_access_token,
    jwt_required, get_jwt_identity
)
from flask_mail import Mail, Message
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, date, timedelta
from apscheduler.schedulers.background import BackgroundScheduler
from threading import Thread
import enum, atexit
from flask_cors import CORS

# --------------------- Flask App Setup ---------------------
app = Flask(__name__)
CORS(
    app,
    resources={r"/*": {"origins": "http://localhost:8080"}},
    supports_credentials=True,
    methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"]
)


# Database
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///expiry.db"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

# JWT
app.config["JWT_SECRET_KEY"] = "secret123"
app.config["JWT_ACCESS_TOKEN_EXPIRES"] = timedelta(days=30)

# Mail
app.config["MAIL_SERVER"] = "smtp.gmail.com"
app.config["MAIL_PORT"] = 587
app.config["MAIL_USE_TLS"] = True
app.config["MAIL_USERNAME"] = "chithramasi25@gmail.com"  # your Gmail
app.config["MAIL_PASSWORD"] = "bxhg wqzy zzip uexe"      # your app password
app.config["ALERT_RECEIVER"] = "chithramasi25@gmail.com" # who receives alerts

db = SQLAlchemy(app)
jwt = JWTManager(app)
mail = Mail(app)

# --------------------- Enums ---------------------
class Role(enum.Enum):
    admin = "admin"
    manager = "manager"

class AlertLevel(enum.Enum):
    attention = "attention"
    emergency = "emergency"
    critical = "critical"

class Status(enum.Enum):
    noticed = "noticed"
    in_progress = "in_progress"
    managed = "managed"
    depleted = "depleted"

# --------------------- Models ---------------------
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(120), unique=True)
    password = db.Column(db.String(200))
    role = db.Column(db.Enum(Role), default=Role.manager)

class Product(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100))
    type = db.Column(db.String(50))
    category = db.Column(db.String(50))

class ExpiryRule(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    product_type = db.Column(db.String(50), unique=True)
    attention_days = db.Column(db.Integer)
    emergency_days = db.Column(db.Integer)
    critical_days = db.Column(db.Integer)

class InventoryBatch(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey("product.id"), nullable=False)
    product = db.relationship("Product")
    batch_number = db.Column(db.String(50))
    expiry_date = db.Column(db.Date)
    quantity = db.Column(db.Integer)
    alert_level = db.Column(db.Enum(AlertLevel))  
    status = db.Column(db.Enum(Status), default=Status.noticed)

# --------------------- Email Functions ---------------------
def send_async_email(app, msg):
    with app.app_context():
        mail.send(msg)

def notify(subject, body):
    if not subject:
        subject = "Alert"
    if not isinstance(subject, str):
        subject = str(subject)
    if not body:
        body = ""

    msg = Message(
        subject=subject,
        sender=app.config["MAIL_USERNAME"],
        recipients=[app.config["ALERT_RECEIVER"]],
        body=body
    )
    Thread(target=send_async_email, args=(app, msg)).start()

# --------------------- Alert Scheduler ---------------------
def check_expiry_alerts():
    with app.app_context():
        today = date.today()
        batches = InventoryBatch.query.filter(InventoryBatch.quantity > 0).all()

        for b in batches:
            if not b.product:
                print(f"Skipping batch {b.id} – no product linked")
                continue
            if not b.expiry_date:
                continue

            days_left = (b.expiry_date - today).days

            rule = ExpiryRule.query.filter_by(product_type=b.product.type).first()
            if not rule:
                continue

            old_alert = b.alert_level

            if days_left <= rule.critical_days:
                b.alert_level = AlertLevel.critical
            elif days_left <= rule.emergency_days:
                b.alert_level = AlertLevel.emergency
            elif days_left <= rule.attention_days:
                b.alert_level = AlertLevel.attention
            else:
                b.alert_level = None

            # Send notification if alert changed and is not None
            if old_alert != b.alert_level and b.alert_level:
                print(f"ALERT: Batch {b.batch_number} ({b.product.name}) "
                      f"is now {b.alert_level.value.upper()} ({days_left} days left)")
                notify(
                    "Product Expiry Alert",
                    f"Batch {b.batch_number} ({b.product.name}) "
                    f"is now {b.alert_level.value.upper()}.\n"
                    f"Expires in {days_left} days."
                )

        db.session.commit()

def start_scheduler():
    scheduler = BackgroundScheduler()
    scheduler.add_job(check_expiry_alerts, "interval", minutes=1)
    scheduler.start()
    atexit.register(lambda: scheduler.shutdown())

# --------------------- Routes ---------------------
@app.route("/register", methods=["POST"])
def register():
    data = request.json
    if not data or not data.get("username") or not data.get("password"):
        return jsonify({"error": "Missing fields"}), 400

    if User.query.filter_by(username=data["username"]).first():
        return jsonify({"error": "User already exists"}), 400

    user = User(
        username=data["username"],
        password=generate_password_hash(data["password"]),
        role=Role(data.get("role", "manager"))
    )
    db.session.add(user)
    db.session.commit()
    return jsonify({"message": "User registered successfully"}), 201

@app.route("/login", methods=["POST"])
def login():
    data = request.json
    user = User.query.filter_by(username=data.get("username")).first()
    if not user or not check_password_hash(user.password, data.get("password")):
        return jsonify({"error": "Invalid credentials"}), 401

    token = create_access_token(identity=str(user.id))
    return jsonify({"access_token": token}), 200

@app.route("/expiry-rules", methods=["POST"])
@jwt_required()
def create_expiry_rule():
    user_id = get_jwt_identity()
    user = User.query.get(user_id)
    if not user or user.role != Role.admin:
        return jsonify({"error": "Admin only"}), 403

    data = request.json
    required = ["product_type", "attention_days", "emergency_days", "critical_days"]
    for field in required:
        if field not in data:
            return jsonify({"error": f"{field} is required"}), 400

    if ExpiryRule.query.filter_by(product_type=data["product_type"]).first():
        return jsonify({"error": "Rule already exists"}), 400

    rule = ExpiryRule(
        product_type=data["product_type"],
        attention_days=data["attention_days"],
        emergency_days=data["emergency_days"],
        critical_days=data["critical_days"]
    )
    db.session.add(rule)
    db.session.commit()
    return jsonify({"message": "Expiry rule created"}), 201


@app.route("/expiry-rules", methods=["GET"])
@jwt_required()
def get_expiry_rules():
    user = User.query.get(get_jwt_identity())
    if not user or user.role != Role.admin:
        return jsonify({"error": "Admin only"}), 403

    rules = ExpiryRule.query.all()

    return jsonify([
        {
            "id": r.id,
            "product_type": r.product_type,
            "attention_days": r.attention_days,
            "emergency_days": r.emergency_days,
            "critical_days": r.critical_days
        } for r in rules
    ]), 200

@app.route("/expiry-rules/<int:rid>", methods=["PUT"])
@jwt_required()
def update_expiry_rule(rid):
    user = User.query.get(get_jwt_identity())
    if not user or user.role != Role.admin:
        return jsonify({"error": "Admin only"}), 403

    rule = ExpiryRule.query.get(rid)
    if not rule:
        return jsonify({"error": "Expiry rule not found"}), 404

    data = request.json

    if "product_type" in data:
        existing = ExpiryRule.query.filter(
            ExpiryRule.product_type == data["product_type"],
            ExpiryRule.id != rid
        ).first()
        if existing:
            return jsonify({"error": "Product type already exists"}), 400
        rule.product_type = data["product_type"]

    if "attention_days" in data:
        rule.attention_days = data["attention_days"]
    if "emergency_days" in data:
        rule.emergency_days = data["emergency_days"]
    if "critical_days" in data:
        rule.critical_days = data["critical_days"]

    db.session.commit()
    return jsonify({"message": "Expiry rule updated"}), 200

@app.route("/expiry-rules/<int:rid>", methods=["DELETE"])
@jwt_required()
def delete_expiry_rule(rid):
    user = User.query.get(get_jwt_identity())
    if not user or user.role != Role.admin:
        return jsonify({"error": "Admin only"}), 403

    rule = ExpiryRule.query.get(rid)
    if not rule:
        return jsonify({"error": "Expiry rule not found"}), 404

    db.session.delete(rule)
    db.session.commit()

    return jsonify({"message": "Expiry rule deleted"}), 200

@app.route("/products", methods=["POST"])
@jwt_required()
def add_product():
    user = User.query.get(get_jwt_identity())
    if user.role != Role.manager:
        return jsonify({"error": "Manager only"}), 403

    data = request.json
    product = Product(
        name=data["name"],
        type=data["type"],
        category=data["category"]
    )
    db.session.add(product)
    db.session.commit()
    return jsonify({"message": "Product added", "product_id": product.id}), 201

@app.route("/products", methods=["GET"])
@jwt_required()
def get_products():
    products = Product.query.all()
    return jsonify([
        {"id": p.id, "name": p.name, "type": p.type, "category": p.category}
        for p in products
    ]), 200
@app.route("/products/<int:id>", methods=["PUT"])
def update_product(id):
    product = Product.query.get(id)

    if not product:
        return jsonify({"error": "Not found"}), 404

    data = request.json

    product.name = data.get("name", product.name)
    product.type = data.get("type", product.type)
    product.category = data.get("category", product.category)

    db.session.commit()   # 🔥 THIS IS CRITICAL

    return jsonify({
        "id": product.id,
        "name": product.name,
        "type": product.type,
        "category": product.category
    })
@app.route("/products/<int:id>", methods=["DELETE"])
def delete_product(id):
    product = Product.query.get(id)

    if not product:
        return jsonify({"error": "Product not found"}), 404

    db.session.delete(product)
    db.session.commit()

    return jsonify({"message": "Product deleted"})

@app.route("/inventory/batch", methods=["POST"])
@jwt_required()
def add_batch():
    user = User.query.get(get_jwt_identity())
    if not user or user.role != Role.manager:
        return jsonify({"error": "Manager only"}), 403

    data = request.json
   
    product = Product.query.get(data["product_id"])
    if not product:
        return jsonify({"error": "Product not found"}), 404

    batch = InventoryBatch(
        product_id=product.id,
        batch_number=data["batch_number"],
        expiry_date=datetime.strptime(data["expiry_date"], "%Y-%m-%d"),
        quantity=data["quantity"]
    )
    db.session.add(batch)
    db.session.commit()
    return jsonify({
        "message": "Batch added",
        "batch_id": batch.id,
        "product_name": product.name
    }), 201


@app.route("/inventory/batch", methods=["GET"])
@jwt_required()
def get_batches():
    user = User.query.get(get_jwt_identity())
    if not user or user.role != Role.manager:
        return jsonify({"error": "Manager only"}), 403

    batches = InventoryBatch.query.all()

    result = []
    for b in batches:
        result.append({
            "batch_id": b.id,
            "product_id": b.product_id,
            "product_name": b.product.name if b.product else None,
            "batch_number": b.batch_number,
            "expiry_date": b.expiry_date.strftime("%Y-%m-%d"),
            "quantity": b.quantity,
            "alert_level": b.alert_level.value if b.alert_level else None,
            "status": b.status.value
        })

    return jsonify(result), 200

@app.route("/inventory/batch/<int:bid>/quantity", methods=["PUT"])
@jwt_required()
def update_quantity(bid):
    user = User.query.get(get_jwt_identity())
    if not user or user.role != Role.manager:
        return jsonify({"error": "Manager only"}), 403

    data = request.json
    if not data or "quantity" not in data:
        return jsonify({"error": "Quantity required"}), 400

    batch = InventoryBatch.query.get(bid)
    if not batch:
        return jsonify({"error": "Batch not found"}), 404

    batch.quantity = data["quantity"]

   
    if batch.quantity == 0:
        batch.status = Status.depleted

    db.session.commit()

    return jsonify({
        "message": "Quantity updated",
        "batch_id": bid,
        "new_quantity": batch.quantity
    }), 200


@app.route("/inventory/batch/<int:bid>/status", methods=["PUT"])
@jwt_required()
def update_status(bid):
    user = User.query.get(get_jwt_identity())
    if not user or user.role != Role.manager:
        return jsonify({"error": "Manager only"}), 403

    data = request.json
    if not data or "status" not in data:
        return jsonify({"error": "Missing 'status' field"}), 400

    batch = InventoryBatch.query.get(bid)
    if not batch:
        return jsonify({"error": "Batch not found"}), 404

    try:
        batch.status = Status(data["status"])
    except ValueError:
        return jsonify({"error": "Invalid status"}), 400

    db.session.commit()

    return jsonify({
        "message": "Status updated",
        "batch_id": bid,
        "new_status": batch.status.value
    }), 200


@app.route("/inventory/batch/<int:bid>", methods=["DELETE"])
@jwt_required()
def delete_batch(bid):
    user = User.query.get(get_jwt_identity())
    if not user or user.role != Role.manager:
        return jsonify({"error": "Manager only"}), 403

    batch = InventoryBatch.query.get(bid)
    if not batch:
        return jsonify({"error": "Batch not found"}), 404

    db.session.delete(batch)
    db.session.commit()
    return jsonify({"message": "Batch deleted", "batch_id": bid}), 200


@app.route("/alerts", methods=["GET"])
@jwt_required()
def get_alerts():
  
    user = User.query.get(get_jwt_identity())
    if not user or user.role != Role.manager:
        return jsonify({"error": "Manager only"}), 403

   
    alerts = InventoryBatch.query.filter(
        InventoryBatch.alert_level.isnot(None),
        InventoryBatch.status != Status.managed,
        InventoryBatch.quantity > 0
    ).all()

  
    result = []
    for b in alerts:
        result.append({
            "batch_id": b.id,
            "batch_number": b.batch_number,
            "product_id": b.product_id,
            "alert_level": b.alert_level.value if b.alert_level else None,
            "status": b.status.value
        })

    return jsonify(result), 200

@app.route("/test-mail")
def test_mail():
    msg = Message(
        "Test Email",
        sender=app.config["MAIL_USERNAME"],
        recipients=[app.config["MAIL_USERNAME"]],
        body="If you received this, Gmail SMTP is working."
    )
    mail.send(msg)
    return "Mail sent"

if __name__ == "__main__":
    with app.app_context():
        db.create_all()
        check_expiry_alerts()  
        start_scheduler()
    app.run(debug=True)