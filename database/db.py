import os

import streamlit as st
from dotenv import load_dotenv

from sqlalchemy import create_engine
from sqlalchemy.engine import URL
from sqlalchemy.orm import DeclarativeBase, sessionmaker


# --------------------------------------------------
# LOAD ENVIRONMENT VARIABLES
# --------------------------------------------------

load_dotenv()


# --------------------------------------------------
# DATABASE CONFIGURATION
# --------------------------------------------------

def get_setting(name):
    """
    Get database settings from Streamlit Secrets first.
    If unavailable, use the local .env file.
    """

    try:
        value = st.secrets.get(name)

        if value is not None and str(value).strip():
            return value

    except Exception:
        pass

    return os.getenv(name)


# --------------------------------------------------
# READ DATABASE CREDENTIALS
# --------------------------------------------------

DB_HOST = get_setting("DB_HOST")
DB_PORT = get_setting("DB_PORT") or 5432
DB_NAME = get_setting("DB_NAME")
DB_USER = get_setting("DB_USER")
DB_PASSWORD = get_setting("DB_PASSWORD")


# --------------------------------------------------
# VALIDATE CONFIGURATION
# --------------------------------------------------

required_settings = {
    "DB_HOST": DB_HOST,
    "DB_NAME": DB_NAME,
    "DB_USER": DB_USER,
    "DB_PASSWORD": DB_PASSWORD,
}

missing_settings = [
    name
    for name, value in required_settings.items()
    if value is None or not str(value).strip()
]

if missing_settings:
    raise ValueError(
        "Missing database configuration: "
        + ", ".join(missing_settings)
    )


# --------------------------------------------------
# CREATE DATABASE URL
# --------------------------------------------------

database_url = URL.create(
    drivername="postgresql+psycopg2",
    username=DB_USER,
    password=DB_PASSWORD,
    host=DB_HOST,
    port=int(DB_PORT),
    database=DB_NAME,
)


# --------------------------------------------------
# SSL CONFIGURATION
# --------------------------------------------------

host = str(DB_HOST).strip().lower()

if host in ("localhost", "127.0.0.1", "::1"):
    # Local PostgreSQL does not require SSL.
    connect_args = {
        "sslmode": "disable"
    }
else:
    # Neon and other remote PostgreSQL connections
    # must use SSL.
    connect_args = {
        "sslmode": "require"
    }


# --------------------------------------------------
# CREATE SQLALCHEMY ENGINE
# --------------------------------------------------

engine = create_engine(
    database_url,
    pool_pre_ping=True,
    pool_size=5,
    max_overflow=10,
    connect_args=connect_args,
)


# --------------------------------------------------
# DATABASE BASE MODEL
# --------------------------------------------------

class Base(DeclarativeBase):
    pass


# --------------------------------------------------
# DATABASE SESSION
# --------------------------------------------------

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
)