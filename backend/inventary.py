from flask import Flask, request, jsonify
from flask_sqlalchemy import SQLAlchemy
from flask_jwt_extended import (
    JWTManager, create_access_token,
    jwt_required, get_jwt_identity
)
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import timedelta

app = Flask(__name__)

# ---------------- CONFIG ----------------
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///inventory.db"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["JWT_SECRET_KEY"] = "inventory-secret"
app.config["JWT_ACCESS_TOKEN_EXPIRES"] = timedelta(hours=1)

db = SQLAlchemy(app)
jwt = JWTManager(app)

# ---------------- MODELS ----------------
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(100), unique=True, nullable=False)
    password = db.Column(db.String(200), nullable=False)
    role = db.Column(db.String(20), default="user")  # admin / user


class Supplier(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    contact = db.Column(db.String(100))


class Product(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    price = db.Column(db.Float, nullable=False)
    stock = db.Column(db.Integer, default=0)

    supplier_id = db.Column(db.Integer, db.ForeignKey("supplier.id"))
    supplier = db.relationship("Supplier", backref="products")


def admin_required():
    user_id = int(get_jwt_identity())
    user = User.query.get(user_id)
    return user and user.role == "admin"


# ---------------- ROUTES ----------------
@app.route("/register", methods=["POST"])
def register():
    data = request.json
    if not data.get("username") or not data.get("password"):
        return jsonify({"error": "Missing fields"}), 400

    if User.query.filter_by(username=data["username"]).first():
        return jsonify({"error": "User exists"}), 400

    user = User(
        username=data["username"],
        password=generate_password_hash(data["password"]),
        role=data.get("role", "user")
    )
    db.session.add(user)
    db.session.commit()
    return jsonify({"message": "User registered"}), 201


@app.route("/login", methods=["POST"])
def login():
    data = request.json
    user = User.query.filter_by(username=data.get("username")).first()

    if not user or not check_password_hash(user.password, data.get("password")):
        return jsonify({"error": "Invalid credentials"}), 401

    access_token = create_access_token(identity=str(user.id))
    return jsonify({"access_token": access_token}), 200


@app.route("/suppliers", methods=["POST"])
@jwt_required()
def add_supplier():
    if not admin_required():
        return jsonify({"error": "Admin only"}), 403

    data = request.json
    if not data or not data.get("name"):
        return jsonify({"error": "Supplier name required"}), 400

    supplier = Supplier(
        name=data["name"],
        contact=data.get("contact")
    )

    db.session.add(supplier)
    db.session.commit()

    return jsonify({"message": "Supplier added"}), 201



@app.route("/suppliers",methods=["GET"])
@jwt_required()
def list_suppilers():

        suppliers=Supplier.query.all()
        return jsonify([
            {"id":s.id,"name":s.name,"contact":s.contact}
            for s in suppliers
        ])

@app.route("/products", methods=["POST"])
@jwt_required()
def add_product():
    if not admin_required():
        return jsonify({"error": "Admin only"}), 403

    data = request.json
    if not data or not data.get("name") or not data.get("price"):
        return jsonify({"error": "Name and price required"}), 400

    product = Product(
        name=data["name"],
        price=data["price"],
        stock=data.get("stock", 0),
        supplier_id=data.get("supplier_id")
    )

    db.session.add(product)
    db.session.commit()

    return jsonify({"message": "Product added"}), 201


@app.route("/products", methods=["GET"])
@jwt_required()
def list_products():
    page = int(request.args.get("page", 1))
    limit = int(request.args.get("limit", 10))

    pagination = Product.query.paginate(
        page=page,
        per_page=limit,
        error_out=False
    )

    return jsonify({
        "total": pagination.total,
        "page": page,
        "pages": pagination.pages,
        "products": [
            {
                "id": p.id,
                "name": p.name,
                "price": p.price,
                "stock": p.stock,
                "supplier": p.supplier.name if p.supplier else None
            }
            for p in pagination.items
        ]
    }), 200

@app.route("/products/<int:pid>", methods=["PUT"])
@jwt_required()
def update_product(pid):
    if not admin_required():
        return jsonify({"error": "Admin only"}), 403

    product = Product.query.get_or_404(pid)
    data = request.json or {}

    product.name = data.get("name", product.name)
    product.price = data.get("price", product.price)
    product.stock = data.get("stock", product.stock)
    product.supplier_id = data.get("supplier_id", product.supplier_id)

    db.session.commit()

    return jsonify({"message": "Product updated"}), 200

@app.route("/products/<int:id>", methods=["DELETE"])
@jwt_required()
def delete_product(id):
    if not admin_required():
        return jsonify({"error": "Admin only"}), 403

    product = Product.query.get_or_404(id)

    db.session.delete(product)
    db.session.commit()

    return jsonify({"message": "Product deleted"}), 200

if __name__ == "__main__":
    with app.app_context():
        db.create_all()
    app.run(debug=True)