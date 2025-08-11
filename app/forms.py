from flask_wtf import FlaskForm
from wtforms import DecimalField, TextAreaField, DateField, IntegerField
from wtforms import StringField, PasswordField, SubmitField, SelectField, BooleanField
from wtforms.validators import DataRequired, Length, EqualTo, ValidationError, NumberRange
from app.models import User


# Style ExpenseForm Dropdown for the type.

class ExpenseForm(FlaskForm):
    description = StringField('Description', validators=[DataRequired()])
    amount = DecimalField('Amount', validators=[DataRequired()])
    date = DateField('Date', validators=[DataRequired()])
    category = SelectField(
        'Category',
        choices=[
            ('Food', 'Food'),
            ('Transport', 'Transport'),
            ('Bills', 'Bills'),
            ('Entertainment', 'Entertainment'),
            ('Other', 'Other')
        ],
        validators=[DataRequired()],
    )
    
    recurring = BooleanField('Recurring')
    
    submit = SubmitField('Add Expense')

    def validate_amount(self, field):
        try:
            float(field.data)
        except (ValueError, TypeError):
            raise ValidationError('Amount must be a number!')



class LoginForm(FlaskForm):
    username = StringField('Username', validators=[DataRequired(), Length(1, 150)])
    password = PasswordField('Password', validators=[DataRequired()])
    submit = SubmitField('Login')

class SignupForm(FlaskForm):
    username = StringField('Username', validators=[DataRequired(), Length(1, 150)])
    password = PasswordField('Password', validators=[DataRequired()])
    confirm_password = PasswordField('Confirm Password', validators=[DataRequired(), EqualTo('password')])
    submit = SubmitField('Sign Up')

    def validate_username(self, username):
        user = User.query.filter_by(username=username.data).first()
        if user:
            raise ValidationError('Username already exists.')

class BudgetForm(FlaskForm):
    category = SelectField('Category', choices=[
        ('Food', 'Food'),
        ('Transport', 'Transport'),
        ('Bills', 'Bills'),
        ('Entertainment', 'Entertainment'),
        ('Other', 'Other')
    ], validators=[DataRequired()])
    limit = DecimalField('Monthly Limit', validators=[DataRequired(), NumberRange(min=0)])
    month = IntegerField('Month (1-12)', validators=[DataRequired(), NumberRange(min=1, max=12)])
    year = IntegerField('Year (e.g., 2025)', validators=[DataRequired()])
    submit = SubmitField('Set Budget')

