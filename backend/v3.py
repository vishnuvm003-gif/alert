from flask import Flask, request, jsonify
from flask_sqlalchemy import SQLAlchemy
from apscheduler.schedulers.background import BackgroundScheduler
from datetime import datetime, date
from threading import Thread
import enum
from flask_mail import Mail, Message


app = Flask(__name__)
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///expiry.db"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False




app.config['MAIL_SERVER'] = 'smtp.gmail.com'
app.config['MAIL_PORT'] = 587
app.config['MAIL_USE_TLS'] = True
app.config['MAIL_USERNAME'] = 'your_email@gmail.com'      
app.config['MAIL_PASSWORD'] = 'your_email_password'        

db = SQLAlchemy(app)
mail = Mail(app)

class Role(enum.Enum):
    admin = "admin"
    manager = "manager"

class Status(enum.Enum):
    noticed = "noticed"
    in_progress = "in_progress"
    managed = "managed"

class AlertLevel(enum.Enum):
    attention = "attention"
    emergency = "emergency"
    critical = "critical"

class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True) 
    role = db.Column(db.Enum(Role))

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
    product_id = db.Column(db.Integer, db.ForeignKey("product.id"))
    batch_number = db.Column(db.String(50))
    expiry_date = db.Column(db.Date)
    quantity = db.Column(db.Integer)
    alert_level = db.Column(db.Enum(AlertLevel), nullable=True)
    last_alert_date = db.Column(db.Date, nullable=True)
    status = db.Column(db.Enum(Status), default=Status.noticed)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

def require_role(expected):
    role = request.headers.get("Role")
    if role != expected:
        return False
    return True

def send_async_email(app, msg):
    """Send email in background thread."""
    with app.app_context():
        mail.send(msg)

def notify_managers(product_name, batch_number, level, days_left):
    """Send email to all managers about an alert."""
    managers = User.query.filter_by(role=Role.manager).all()
    for manager in managers:
        msg = Message(
            subject=f"Expiry Alert: {product_name} | {level.value.upper()}",
            sender=app.config['MAIL_USERNAME'],
            recipients=[manager.username],
            body=(
                f"Product: {product_name}\n"
                f"Batch: {batch_number}\n"
                f"Alert Level: {level.value.upper()}\n"
                f"Days Left: {days_left}\n\n"
                "Please take action accordingly."
            )
        )
        Thread(target=send_async_email, args=(app, msg)).start()
@app.route("/expiry-rules", methods=["POST"])
def create_expiry_rule():
    if not require_role("admin"):
        return jsonify({"error": "Admin only"}), 403

    data = request.json
    required_fields = ["product_type", "attention_days", "emergency_days", "critical_days"]
    for field in required_fields:
        if field not in data:
            return jsonify({"error": f"{field} is required"}), 400

    if ExpiryRule.query.filter_by(product_type=data["product_type"]).first():
        return jsonify({"error": "Rule for this product_type already exists"}), 400

    rule = ExpiryRule(
        product_type=data["product_type"],
        attention_days=data["attention_days"],
        emergency_days=data["emergency_days"],
        critical_days=data["critical_days"]
    )

    db.session.add(rule)
    db.session.commit()

    return jsonify({"message": "Expiry rule created successfully"}), 201



if __name__ == "__main__":
    app.run(debug=True)
