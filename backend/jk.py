from flask import Flask, request, jsonify
from flask_sqlalchemy import SQLAlchemy
from flask_jwt_extended import JWTManager, create_access_token, jwt_required
app = Flask(__name__)
app.config["SECRET_KEY"]="my secret key"
app.config["SQLALCHEMY_DATABASE_URI"]="sqlite:///user.db"


db = SQLAlchemy(app)
 
jwt = JWTManager(app)

class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50))
    password = db.Column(db.String(50))

# create database

with app.app_context():
    db.create_all()

@app.route("/signup", methods=["POST"])
def signup():
    data = request.json                     # get data
    user = User(                            # create user
        username=data["username"],
        password=data["password"]
    )
    db.session.add(user)                    # add to db
    db.session.commit()                     # save
    return jsonify({"msg": "User created"}) 

@app.route("/login", methods=["POST"])
def login():
    data = request.json

    user = User.query.filter_by(            # check user
        username=data["username"],
        password=data["password"]
    ).first()

    if not user:
        return jsonify({"msg": "Invalid"}), 401

    token = create_access_token(identity="ok")  # create jwt
    return jsonify({"token": token})


if __name__ == "__main__":
    app.run(debug=True)