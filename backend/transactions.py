from flask import Flask, request, jsonify
from flask_sqlalchemy import SQLAlchemy
from flask_jwt_extended import (
    JWTManager, create_access_token,
    jwt_required, get_jwt_identity
)
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, date

# ---------------- APP SETUP ----------------
app = Flask(__name__)

app.config["SECRET_KEY"] = "my-secret-key"
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///expenses.db"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["JWT_SECRET_KEY"] = "jwt-secret-key"

db = SQLAlchemy(app)
jwt = JWTManager(app)

# ---------------- MODELS ----------------
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(210), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Transaction(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    amount = db.Column(db.Float, nullable=False)
    type = db.Column(db.String(10), nullable=False)
    category = db.Column(db.String(50), nullable=False)
    description = db.Column(db.String(200))
    date = db.Column(db.Date, default=date.today)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)


# ---------------- DB INIT ----------------
with app.app_context():
    db.create_all()

# ---------------- ROUTES ----------------

# ✅ Register
@app.route("/register", methods=["POST"])
def register():
    data = request.get_json()

    if not data or "email" not in data or "password" not in data:
        return jsonify({"error": "Email and password required"}), 400

    if User.query.filter_by(email=data["email"]).first():
        return jsonify({"error": "User already exists"}), 409

    user = User(email=data["email"])
    user.set_password(data["password"])

    db.session.add(user)
    db.session.commit()

    return jsonify({"message": "User registered successfully"}), 201


# ✅ Login
@app.route("/login", methods=["POST"])
def login():
    data = request.get_json()

    user = User.query.filter_by(email=data.get("email")).first()

    if not user or not user.check_password(data.get("password")):
        return jsonify({"error": "Invalid credentials"}), 401

    # 🔑 JWT identity MUST be string
    token = create_access_token(identity=str(user.id))

    return jsonify({"access_token": token}), 200

@app.route("/transactions", methods=["POST"])
@jwt_required()
def add_transaction():
    user_id = int(get_jwt_identity())
    data = request.get_json()

    if not data:
        return jsonify({"error": "JSON body required"}), 400

    for field in ["amount", "type", "category"]:
        if field not in data:
            return jsonify({"error": f"{field} is required"}), 400

    if data["type"] not in ["income", "expense"]:
        return jsonify({"error": "type must be 'income' or 'expense'"}), 400

    if "date" in data:
        try:
            txn_date = datetime.strptime(data["date"], "%Y-%m-%d").date()
        except ValueError:
            return jsonify({"error": "date must be YYYY-MM-DD"}), 400
    else:
        txn_date = date.today()

    txn = Transaction(
        amount=float(data["amount"]),
        type=data["type"],
        category=data["category"],
        description=data.get("description"),
        date=txn_date,
        user_id=user_id
    )

    db.session.add(txn)
    db.session.commit()

    return jsonify({"message": "Transaction added"}), 201

@app.route("/transactions", methods=["GET"])
@jwt_required()
def get_transactions():
    user_id = int(get_jwt_identity())

    transactions = Transaction.query.filter_by(user_id=user_id).all()

    result = []
    for t in transactions:
        result.append({
            "id": t.id,
            "amount": t.amount,
            "type": t.type,
            "category": t.category,
            "description": t.description,
            "date": t.date.strftime("%Y-%m-%d")
        })

@app.route("/reports/monthly", methods=["GET"])
@jwt_required()
def monthly_report():
    user_id = get_jwt_identity()

    result = db.session.query(
        Transaction.type,
        func.sum(Transaction.amount)
    ).filter_by(user_id=user_id)\
     .group_by(Transaction.type)\
     .all()

    return jsonify({row[0]: row[1] for row in result})


@app.route("/reports/category", methods=["GET"])
@jwt_required()
def category_report():
    user_id = get_jwt_identity()

    result = db.session.query(
        Transaction.category,
        func.sum(Transaction.amount)
    ).filter_by(user_id=user_id, type="expense")\
     .group_by(Transaction.category)\
     .all()

    return jsonify({row[0]: row[1] for row in result})


    return jsonify(result), 200



if __name__ == "__main__":
    app.run(debug=True)
