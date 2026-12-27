"""Sign up, log in, log out and account management."""

from flask import Blueprint, abort, current_app, flash, redirect, render_template, session, url_for
from flask_login import current_user, login_required, login_user, logout_user
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from app import stats
from app.extensions import db, limiter
from app.forms import ChangePasswordForm, DeleteAccountForm, LoginForm, SignupForm
from app.models import Budget, Expense, User
from app.utils import next_path

bp = Blueprint("auth", __name__)

_dummy_hash: str | None = None


def _burn_password_check(password: str) -> None:
    """Spend the time of a real check so a missing username answers no faster."""
    global _dummy_hash
    if _dummy_hash is None:
        _dummy_hash = generate_password_hash("not-a-real-password")
    check_password_hash(_dummy_hash, password)


@bp.route("/login", methods=["GET", "POST"])
@limiter.limit("10 per minute; 60 per hour", methods=["POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))
    form = LoginForm()
    if form.validate_on_submit():
        user = db.session.scalar(select(User).where(User.username == form.username.data))
        if user is None:
            _burn_password_check(form.password.data)
        elif user.check_password(form.password.data):
            login_user(user)
            # A permanent session lasts PERMANENT_SESSION_LIFETIME; otherwise
            # it ends when the browser closes.
            session.permanent = form.remember.data
            return redirect(next_path(url_for("main.dashboard")))
        flash("That username and password don't match.", "error")
    return render_template("auth/login.html", form=form, next=next_path(""))


@bp.route("/signup", methods=["GET", "POST"])
@limiter.limit("5 per minute; 20 per hour", methods=["POST"])
def signup():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))
    if not current_app.config["ALLOW_SIGNUP"]:
        abort(404)
    form = SignupForm()
    if form.validate_on_submit():
        user = User(username=form.username.data)
        user.set_password(form.password.data)
        db.session.add(user)
        try:
            db.session.commit()
        except IntegrityError:
            # Someone took the name between validation and commit.
            db.session.rollback()
            form.username.errors.append("That username is taken.")
        else:
            login_user(user)
            session.permanent = True
            return redirect(url_for("main.dashboard"))
    return render_template("auth/signup.html", form=form)


@bp.post("/logout")
@login_required
def logout():
    logout_user()
    session.clear()
    return redirect(url_for("auth.login"))


@bp.get("/account")
@login_required
def account():
    return _render_account(ChangePasswordForm(), DeleteAccountForm())


def _render_account(password_form, delete_form, status: int = 200):
    expense_count = db.session.scalar(
        select(func.count(Expense.id)).where(Expense.user_id == current_user.id)
    )
    return (
        render_template(
            "account.html",
            password_form=password_form,
            delete_form=delete_form,
            expense_count=expense_count,
            has_sample=stats.has_sample_data(current_user.id),
        ),
        status,
    )


@bp.post("/account/password")
@login_required
@limiter.limit("10 per minute")
def change_password():
    form = ChangePasswordForm()
    if form.validate_on_submit():
        if current_user.check_password(form.current_password.data):
            user = current_user._get_current_object()
            user.set_password(form.new_password.data)
            # A new password signs every other device out; this one stays in.
            user.end_all_sessions()
            db.session.commit()
            login_user(user)
            flash("Password updated. Other devices have been signed out.", "success")
            return redirect(url_for("auth.account"))
        form.current_password.errors.append("That isn't your current password.")
    flash("Password not changed. Check the highlighted field.", "error")
    return _render_account(form, DeleteAccountForm(formdata=None), 400)


@bp.post("/account/delete")
@login_required
@limiter.limit("10 per minute")
def delete_account():
    form = DeleteAccountForm()
    if form.validate_on_submit():
        if current_user.check_password(form.password.data):
            user_id = current_user.id
            logout_user()
            session.clear()
            db.session.execute(delete(Expense).where(Expense.user_id == user_id))
            db.session.execute(delete(Budget).where(Budget.user_id == user_id))
            db.session.execute(delete(User).where(User.id == user_id))
            db.session.commit()
            flash("Your account and all of its data have been deleted.", "success")
            return redirect(url_for("auth.login"))
        form.password.errors.append("That isn't your password.")
    flash("Account not deleted. Check your password.", "error")
    return _render_account(ChangePasswordForm(formdata=None), form, 400)
