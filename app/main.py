"""The app itself: dashboard, expenses, budgets and reports."""

from __future__ import annotations

import csv
import io
from datetime import timedelta
from decimal import Decimal
from itertools import groupby

from flask import (
    Blueprint,
    Response,
    abort,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user, login_required
from sqlalchemy import func, select, text

from app import stats
from app.categories import CATEGORIES, CATEGORY_KEYS, get_category
from app.extensions import db, limiter
from app.forms import BudgetsForm, ExpenseForm
from app.models import Budget, Expense, to_cents
from app.sample_data import clear_sample_data, load_sample_data
from app.utils import MAX_YEAR, MIN_YEAR, Month, average, format_money, next_path, percent, today

bp = Blueprint("main", __name__)

PER_PAGE = 50
# Far beyond any real ledger; keeps the page offset inside database limits.
MAX_PAGE = 100_000
# Every month an expense can be dated in, so none is left out of the filter.
MAX_MONTH_OPTIONS = (MAX_YEAR - MIN_YEAR + 1) * 12
REPORT_RANGES = (3, 6, 12)
# Spreadsheet apps run cells that start with these as formulas.
CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


# --- Dashboard -------------------------------------------------------------


@bp.get("/")
@login_required
def dashboard():
    user_id = current_user.id
    now = today()
    current = Month.of(now)
    month = Month.parse(request.args.get("month")) or current
    month = min(month, current)
    is_current = month == current

    total = stats.total_between(user_id, month.first_day, month.end)
    count = stats.count_between(user_id, month.first_day, month.end)
    daily = stats.daily_totals(user_id, month)
    days_counted = now.day if is_current else month.days

    # Compare like with like: a month in progress is measured against the
    # same number of days of the previous month.
    previous = month.prev()
    if is_current:
        cutoff = previous.day(now.day)
        previous_total = stats.total_between(
            user_id, previous.first_day, cutoff + timedelta(days=1)
        )
        if cutoff == previous.last_day:
            compare_label = previous.name
        elif cutoff.day == 1:
            compare_label = f"{previous.short_name} 1"
        else:
            compare_label = f"{previous.short_name} 1\u2013{cutoff.day}"
    else:
        previous_total = stats.total_between(user_id, previous.first_day, previous.end)
        compare_label = previous.name
    change = percent(total - previous_total, previous_total) if previous_total else None

    by_category = stats.category_totals(user_id, month.first_day, month.end)
    top_amount = max(by_category.values(), default=0)
    breakdown = sorted(
        (
            {
                "category": get_category(key),
                "amount": amount,
                "share": percent(amount, total),
                "bar": amount * 100 / top_amount,
            }
            for key, amount in by_category.items()
        ),
        key=lambda row: row["amount"],
        reverse=True,
    )

    budget_rows = stats.budget_rows(stats.budget_limits(user_id), by_category)
    budget = stats.budget_summary(budget_rows)
    # Show the budgets closest to (or furthest past) their limit first.
    budget_rows.sort(key=lambda row: row["spent"] / row["limit"], reverse=True)

    return render_template(
        "dashboard.html",
        month=month,
        current=current,
        is_current=is_current,
        total=total,
        count=count,
        daily=[
            {"date": month.day(index + 1), "amount": amount} for index, amount in enumerate(daily)
        ],
        daily_average=average(total, days_counted),
        days_counted=days_counted,
        previous_total=previous_total,
        compare_label=compare_label,
        change=change,
        breakdown=breakdown,
        budget=budget,
        budget_rows=budget_rows[:4],
        recent=stats.recent_expenses(user_id, month.first_day, month.end),
        largest=stats.largest_expense(user_id, month.first_day, month.end),
        recurring=stats.recurring_between(user_id, month.first_day, month.end),
        has_any=total > 0 or stats.has_expenses(user_id),
        has_sample=stats.has_sample_data(user_id),
    )


# --- Expenses --------------------------------------------------------------


def _expense_filters():
    """Read the list filters from the query string.

    Returns (criteria, scope) where scope describes what was selected, for
    the template and for building links.
    """
    current = Month.of(today())
    raw_month = request.args.get("month", "")
    month = None if raw_month == "all" else (Month.parse(raw_month) or current)
    category = request.args.get("category", "")
    if category not in CATEGORY_KEYS:
        category = ""
    # PostgreSQL refuses text containing a NUL byte.
    search = request.args.get("q", "").replace("\x00", "").strip()[:60]

    criteria = [Expense.user_id == current_user.id]
    if month:
        criteria += [Expense.date >= month.first_day, Expense.date < month.end]
    if category:
        criteria.append(Expense.category == category)
    if search:
        criteria.append(Expense.description.icontains(search, autoescape=True))

    scope = {
        "month": month,
        "month_key": month.key if month else "all",
        "category": category,
        "q": search,
    }
    return criteria, scope


@bp.get("/expenses")
@login_required
def expenses():
    criteria, scope = _expense_filters()
    filters = {key: value for key in ("category", "q") if (value := scope[key])}
    filters["month"] = scope["month_key"]

    query = select(Expense).where(*criteria).order_by(Expense.date.desc(), Expense.id.desc())
    number = min(max(request.args.get("page", 1, type=int) or 1, 1), MAX_PAGE)
    page = db.paginate(
        query, page=number, per_page=PER_PAGE, max_per_page=PER_PAGE, error_out=False
    )
    if number > 1 and not page.items:
        # Past the end, for example after deleting the only row on the last
        # page: show the last page that exists instead of an empty one.
        return redirect(url_for("main.expenses", page=max(page.pages, 1), **filters))
    total = db.session.scalar(
        select(func.coalesce(func.sum(Expense.amount_cents), 0)).where(*criteria)
    )

    # Day totals come from the database so a day split across two pages
    # still shows its full total.
    dates = {expense.date for expense in page.items}
    day_totals = dict(
        db.session.execute(
            select(Expense.date, func.sum(Expense.amount_cents))
            .where(*criteria, Expense.date.in_(dates))
            .group_by(Expense.date)
        ).all()
    )
    days = [
        {"date": day, "total": day_totals.get(day, 0), "expenses": list(items)}
        for day, items in groupby(page.items, key=lambda expense: expense.date)
    ]

    # Offer every month from the first recorded expense up to now.
    current = Month.of(today())
    first = stats.first_expense_date(current_user.id)
    selected = scope["month"] or current
    oldest = min(Month.of(first) if first else current, selected)
    months = []
    cursor = max(current, selected)
    while cursor >= oldest and len(months) < MAX_MONTH_OPTIONS:
        months.append(cursor)
        cursor = cursor.prev()
    if selected not in months:
        months.append(selected)

    return render_template(
        "expenses/list.html",
        days=days,
        page=page,
        total=total,
        scope=scope,
        months=months,
        filters=filters,
        has_any=page.total > 0 or stats.has_expenses(current_user.id),
    )


@bp.get("/expenses/export.csv")
@login_required
def export_expenses():
    criteria, scope = _expense_filters()
    query = select(Expense).where(*criteria).order_by(Expense.date, Expense.id)

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["Date", "Description", "Category", "Amount", "Recurring"])
    for expense in db.session.scalars(query):
        description = expense.description
        if description.startswith(CSV_FORMULA_PREFIXES):
            description = "'" + description
        writer.writerow(
            [
                expense.date.isoformat(),
                description,
                expense.category_info.label,
                f"{expense.amount:.2f}",
                "yes" if expense.recurring else "no",
            ]
        )

    filename = f"expenses-{scope['month_key']}.csv"
    return Response(
        # The byte-order mark makes Excel read the file as UTF-8.
        "\ufeff" + buffer.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _own_expense(expense_id: int) -> Expense:
    """Return the current user's expense, or 404 (also for someone else's)."""
    expense = db.session.get(Expense, expense_id)
    if expense is None or expense.user_id != current_user.id:
        abort(404)
    return expense


def _list_url_for(expense: Expense) -> str:
    return url_for("main.expenses", month=Month.of(expense.date).key)


@bp.route("/expenses/new", methods=["GET", "POST"])
@login_required
def new_expense():
    form = ExpenseForm()
    if request.method == "GET":
        form.date.data = today()
        category = request.args.get("category")
        if category in CATEGORY_KEYS:
            form.category.data = category
    if form.validate_on_submit():
        expense = Expense(user_id=current_user.id)
        _apply_form(expense, form)
        db.session.add(expense)
        db.session.commit()
        flash(f"Added {format_money(expense.amount_cents)} for {expense.description}.", "success")
        if "add_another" in request.form:
            return redirect(url_for("main.new_expense", category=expense.category))
        return redirect(next_path(_list_url_for(expense)))
    status = _rejected(form, "Not saved. Check the highlighted fields.")
    back = next_path(url_for("main.expenses"))
    return render_template("expenses/form.html", form=form, expense=None, back=back), status


@bp.route("/expenses/<int(max=2147483647):expense_id>/edit", methods=["GET", "POST"])
@login_required
def edit_expense(expense_id: int):
    expense = _own_expense(expense_id)
    form = ExpenseForm(obj=expense)
    if form.validate_on_submit():
        _apply_form(expense, form)
        # An edited row is the user's own data now, so "remove sample data"
        # must leave it alone.
        expense.is_sample = False
        db.session.commit()
        flash("Expense updated.", "success")
        return redirect(next_path(_list_url_for(expense)))
    status = _rejected(form, "Not saved. Check the highlighted fields.")
    back = next_path(_list_url_for(expense))
    return render_template("expenses/form.html", form=form, expense=expense, back=back), status


def _rejected(form, message: str) -> int:
    """Return the status for re-rendering `form`, saying so if it was rejected.

    The message appears as a toast, so the failure is visible wherever the
    page happens to be scrolled.
    """
    if not form.is_submitted():
        return 200
    flash(message, "error")
    return 400


def _apply_form(expense: Expense, form: ExpenseForm) -> None:
    expense.description = form.description.data
    expense.amount_cents = to_cents(form.amount.data)
    expense.category = form.category.data
    expense.date = form.date.data
    expense.recurring = form.recurring.data


@bp.post("/expenses/<int(max=2147483647):expense_id>/delete")
@login_required
def delete_expense(expense_id: int):
    expense = _own_expense(expense_id)
    fallback = _list_url_for(expense)
    db.session.delete(expense)
    db.session.commit()
    flash("Expense deleted.", "success")
    return redirect(next_path(fallback))


# --- Budgets ---------------------------------------------------------------


@bp.route("/budgets", methods=["GET", "POST"])
@login_required
def budgets():
    user_id = current_user.id
    existing = {
        budget.category: budget
        for budget in db.session.scalars(select(Budget).where(Budget.user_id == user_id))
    }
    form = BudgetsForm(
        data={key: Decimal(budget.limit_cents) / 100 for key, budget in existing.items()}
    )

    if form.validate_on_submit():
        for category in CATEGORIES:
            amount = form[category.key].data
            cents = to_cents(amount) if amount else 0
            budget = existing.get(category.key)
            if cents and budget is None:
                db.session.add(Budget(user_id=user_id, category=category.key, limit_cents=cents))
            elif cents and budget.limit_cents != cents:
                budget.limit_cents = cents
                budget.is_sample = False
            elif not cents and budget is not None:
                db.session.delete(budget)
        db.session.commit()
        flash("Budgets saved.", "success")
        return redirect(url_for("main.budgets"))

    month = Month.of(today())
    spent = stats.category_totals(user_id, month.first_day, month.end)
    limits = {key: budget.limit_cents for key, budget in existing.items()}
    rows = stats.budget_rows(limits, spent)
    by_key = {row["category"].key: row for row in rows}
    status = _rejected(form, "Budgets not saved. Check the highlighted amount.")
    return (
        render_template(
            "budgets.html",
            form=form,
            month=month,
            summary=stats.budget_summary(rows),
            rows=[
                by_key.get(c.key) or {"category": c, "spent": spent.get(c.key, 0), "limit": None}
                for c in CATEGORIES
            ],
        ),
        status,
    )


# --- Reports ---------------------------------------------------------------


@bp.get("/reports")
@login_required
def reports():
    user_id = current_user.id
    span = request.args.get("months", type=int)
    if span not in REPORT_RANGES:
        span = 6
    current = Month.of(today())
    months = [current.shift(-offset) for offset in reversed(range(span))]
    start, end = months[0].first_day, months[-1].end

    series = [
        {"month": month, "amount": amount, "count": count}
        for month, (amount, count) in zip(
            months, stats.monthly_totals(user_id, months), strict=True
        )
    ]
    total = sum(point["amount"] for point in series)
    count = sum(point["count"] for point in series)

    # Average over the months since the first expense, so a new account's
    # average isn't diluted by months before it existed.
    first = stats.first_expense_date(user_id)
    active = [m for m in months if first and m >= Month.of(first)] or months[-1:]
    by_category = stats.category_totals(user_id, start, end)
    top_amount = max(by_category.values(), default=0)
    breakdown = sorted(
        (
            {
                "category": get_category(key),
                "amount": amount,
                "share": percent(amount, total),
                "bar": amount * 100 / top_amount,
            }
            for key, amount in by_category.items()
        ),
        key=lambda row: row["amount"],
        reverse=True,
    )

    return render_template(
        "reports.html",
        span=span,
        ranges=REPORT_RANGES,
        months=months,
        series=series,
        total=total,
        monthly_average=average(total, len(active)),
        active_months=len(active),
        highest=max(series, key=lambda point: point["amount"]) if total else None,
        breakdown=breakdown,
        top=stats.top_expenses(user_id, start, end),
        count=count,
        average_expense=average(total, count),
    )


# --- Sample data -----------------------------------------------------------


@bp.post("/sample-data")
@login_required
@limiter.limit("6 per hour")
def add_sample_data():
    if stats.has_sample_data(current_user.id):
        flash("Sample data is already loaded.", "info")
    else:
        added = load_sample_data(current_user.id, today())
        flash(f"Loaded {added} sample expenses. Remove them any time from Account.", "success")
    return redirect(url_for("main.dashboard"))


@bp.post("/sample-data/clear")
@login_required
def remove_sample_data():
    removed = clear_sample_data(current_user.id)
    flash(f"Removed {removed} sample expenses.", "success")
    return redirect(next_path(url_for("main.dashboard")))


# --- Health check ----------------------------------------------------------


@bp.get("/healthz")
@limiter.exempt
def healthz():
    """Liveness probe for the hosting platform: checks the database answers."""
    try:
        db.session.execute(text("SELECT 1"))
    except Exception:
        return Response("database unavailable", status=503, mimetype="text/plain")
    return Response("ok", mimetype="text/plain")
