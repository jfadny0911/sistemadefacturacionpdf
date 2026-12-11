import base64
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from html import escape
from io import BytesIO

import pandas as pd
import streamlit as st
from fpdf import FPDF
from sqlalchemy import text


# ============================================================
# CONFIGURACIÓN
# ============================================================
st.set_page_config(
    page_title="Henrry's Garage | Professional System",
    page_icon="🛠️",
    layout="wide",
)

# Conexión configurada en .streamlit/secrets.toml:
# [connections.postgresql]
# url = "postgresql://USER:PASSWORD@HOST/DB?sslmode=require"
conn = st.connection("postgresql", type="sql")

STATE_TAXES = {
    "Texas": 8.25,
    "California": 7.25,
    "Florida": 6.00,
    "Nevada": 8.38,
    "New York": 8.00,
    "Arizona": 5.60,
    "Georgia": 4.00,
    "Illinois": 6.25,
    "Colorado": 2.90,
    "Washington": 6.50,
}

BLUE = (22, 58, 105)
ORANGE = (255, 165, 0)
LIGHT_GRAY = (245, 245, 245)
DARK = (30, 30, 30)


# ============================================================
# ESTADO DE STREAMLIT
# ============================================================
if "address_rows" not in st.session_state:
    st.session_state.address_rows = [""]

if "service_rows" not in st.session_state:
    st.session_state.service_rows = [{"desc": "", "qty": 1, "price": 0.0}]

if "last_pdf" not in st.session_state:
    st.session_state.last_pdf = None


# ============================================================
# FUNCIONES AUXILIARES
# ============================================================
def money(value):
    """Convierte un valor a Decimal de forma segura."""
    try:
        return Decimal(str(value or 0))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal("0.00")


def money_float(value):
    return float(money(value).quantize(Decimal("0.01")))


def clean_text(value):
    """Evita errores con caracteres no compatibles con Helvetica."""
    return str(value or "").encode("latin-1", "replace").decode("latin-1")


def calculate_totals(services, tax_rate):
    subtotal = sum(
        (money(item.get("qty", 0)) * money(item.get("price", 0))
         for item in services),
        Decimal("0.00"),
    )
    subtotal = subtotal.quantize(Decimal("0.01"))
    tax = (subtotal * money(tax_rate) / Decimal("100")).quantize(
        Decimal("0.01")
    )
    total = (subtotal + tax).quantize(Decimal("0.01"))
    return subtotal, tax, total


def normalize_services(services):
    """Conserva únicamente servicios con descripción y valores válidos."""
    normalized = []
    for item in services:
