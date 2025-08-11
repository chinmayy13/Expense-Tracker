from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask_wtf import CSRFProtect
from flask_login import LoginManager


app = Flask(__name__)

# Login Authentication

app.config['SECRET_KEY'] = 'hello@123'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///expenses.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)
csrf = CSRFProtect(app)

login_manager = LoginManager(app)
login_manager.login_view = 'login'

from app import routes, models

from app.models import User

@login_manager.user_loader

def load_user(user_id):
    return User.query.get(int(user_id))

from app import routes, models
