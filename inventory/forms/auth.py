from flask_wtf import FlaskForm
from wtforms import BooleanField, PasswordField, StringField
from wtforms.validators import DataRequired, Length


class LoginForm(FlaskForm):
    identity = StringField("Username atau email", validators=[
        DataRequired(message="Username atau email wajib diisi."), Length(max=120)])
    password = PasswordField("Password", validators=[
        DataRequired(message="Password wajib diisi."), Length(max=128)])
    remember = BooleanField("Ingat saya")
