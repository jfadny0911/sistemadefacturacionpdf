import base64
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

import pandas as pd
import streamlit as st
from fpdf import FPDF
from sqlalchemy import text

# -----------------------------------------------------------------------------
# HENRRY'S GARAGE SYSTEM
# Requiere las tablas existentes: invoices e invoice_items.
# -----------------------------------------------------------------------------
st.set_page_config(page_title="Henrry's Garage | Professional System", layout="wide")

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

# Conexión configurada en .streamlit/secrets.toml como [connections.postgresql]
# url = "postgresql://..."
@st.cache_resource
def get_connection():
    return st.connection("postgresql", type="sql")

conn = get_connection()

# -----------------------------------------------------------------------------
# ESTILOS
# -----------------------------------------------------------------------------
st.markdown(
    """
    <style>
    /* Tema claro: evita texto blanco sobre fondo claro */
    :root { color-scheme: light; }
    .stApp,
    [data-testid="stAppViewContainer"],
    [data-testid="stMain"] {
        background-color: #f5f7fb !important;
        color: #243247 !important;
    }

    /* Texto general y encabezados */
    html, body, [class*="css"], p, span, label,
    [data-testid="stWidgetLabel"],
    [data-testid="stMarkdownContainer"],
    [data-testid="stCaptionContainer"] {
        color: #243247;
    }
    h1, h2, h3, h4 {
        color: #163a69 !important;
    }

    /* Campos de entrada: fondo blanco y texto oscuro */
    input, textarea,
    [data-baseweb="select"] > div,
    [data-baseweb="input"] > div {
        background-color: #ffffff !important;
        color: #243247 !important;
        border-color: #cbd5e1 !important;
    }
    input::placeholder, textarea::placeholder {
        color: #64748b !important;
        opacity: 1;
    }
    [data-testid="stDateInput"] input,
    [data-testid="stNumberInput"] input {
        color: #243247 !important;
    }

    /* Interruptor de impuestos estilo iPhone / AssistiveTouch */
    [data-testid="stToggle"] [role="switch"],
    [data-testid="stToggle"] button[role="switch"] {
        width: 46px !important;
        min-width: 46px !important;
        height: 27px !important;
        min-height: 27px !important;
        border: 0 !important;
        border-radius: 999px !important;
        background: #34c759 !important;
        box-shadow: none !important;
        transition: background-color .2s ease-in-out !important;
    }
    [data-testid="stToggle"] [role="switch"][aria-checked="false"],
    [data-testid="stToggle"] button[role="switch"][aria-checked="false"] {
        background: #c7c7cc !important;
    }
    [data-testid="stToggle"] [role="switch"] > div,
    [data-testid="stToggle"] button[role="switch"] > div {
        width: 21px !important;
        height: 21px !important;
        border-radius: 50% !important;
        background: #ffffff !important;
        box-shadow: 0 1px 3px rgba(0, 0, 0, .25) !important;
    }
    [data-testid="stToggle"] [role="switch"]:focus-visible,
    [data-testid="stToggle"] button[role="switch"]:focus-visible {
        outline: 3px solid rgba(52, 199, 89, .25) !important;
        outline-offset: 2px !important;
    }
    [data-testid="stToggle"] label,
    [data-testid="stToggle"] label span {
        color: #243247 !important;
    }

    /* Pestañas */
    button[data-baseweb="tab"] {
        color: #475569 !important;
    }
    button[data-baseweb="tab"][aria-selected="true"] {
        color: #163a69 !important;
    }

    /* Botones azul corporativo y hover naranja */
    div.stButton > button, div.stDownloadButton > button {
        background: #163a69 !important;
        color: #ffffff !important;
        border: 0;
        border-radius: 8px;
        padding: .55rem 1rem;
    }
    div.stButton > button:hover, div.stDownloadButton > button:hover {
        background: #ffa500 !important;
        color: #163a69 !important;
        border-color: #ffa500 !important;
    }

    /* Mantener la barra lateral oscura con texto blanco */
    [data-testid="stSidebar"] {
        background-color: #202020 !important;
    }
    [data-testid="stSidebar"] * {
        color: #f8fafc;
    }
    [data-testid="stSidebar"] input {
        background-color: #303030 !important;
        color: #ffffff !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# -----------------------------------------------------------------------------
# UTILIDADES
# -----------------------------------------------------------------------------
def money(value):
    """Convierte valores a Decimal de dos decimales de forma segura."""
    try:
        return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, TypeError, ValueError):
        return Decimal("0.00")


def money_float(value):
    return float(money(value))


def normalize_services(services):
    normalized = []
    for item in services:
        description = str(item.get("desc", "")).strip()
        if not description:
            continue
        quantity = int(item.get("qty", 1))
        price = money(item.get("price", 0))
        if quantity < 1:
            raise ValueError("La cantidad de cada servicio debe ser al menos 1.")
        if price < 0:
            raise ValueError("El precio de un servicio no puede ser negativo.")
        normalized.append({"desc": description, "qty": quantity, "price": float(price)})
    return normalized


def format_date(value):
    if isinstance(value, (date, datetime)):
        return value.strftime("%m/%d/%Y")
    return str(value or "")


def pdf_bytes(pdf):
    output = pdf.output()
    return bytes(output) if isinstance(output, (bytearray, bytes)) else output.encode("latin-1")

# -----------------------------------------------------------------------------
# GENERACIÓN DEL PDF
# -----------------------------------------------------------------------------
class ModernInvoice(FPDF):
    def __init__(self):
        super().__init__(orientation="P", unit="mm", format="A4")
        self.set_auto_page_break(auto=True, margin=18)
        self.azul_vivo = (22, 58, 105)
        self.naranja_vivo = (255, 165, 0)
        self.gris_fondo = (245, 245, 245)

    def draw_header(self, data):
        self.set_fill_color(*self.azul_vivo)
        self.rect(0, 0, 210, 45, "F")
        self.set_fill_color(*self.naranja_vivo)
        self.rect(0, 0, 210, 2, "F")

        logo_path = Path("logo.png")
        if logo_path.exists():
            try:
                self.image(str(logo_path), 10, 6, 36)
            except Exception:
                pass

        admin_x = 52
        self.set_xy(admin_x, 8)
        self.set_font("Helvetica", "B", 18)
        self.set_text_color(255, 255, 255)
        self.cell(70, 8, "HENRRY'S GARAGE", ln=True)

        self.set_xy(admin_x, 18)
        self.set_font("Helvetica", "", 9)
        self.set_text_color(220, 220, 220)
        admin_info = f"{data.get('address', '')}\nPhone: {data.get('phone', '')}\nEmail: {data.get('email', '')}"
        self.multi_cell(72, 4.5, admin_info)

        self.set_xy(120, 7)
        self.set_font("Helvetica", "B", 34)
        self.set_text_color(*self.naranja_vivo)
        self.cell(80, 15, "INVOICE", align="R")

        self.set_text_color(255, 255, 255)
        self.set_font("Helvetica", "", 9)
        self.set_xy(135, 25)
        self.cell(25, 5, "Invoice No:")
        self.set_font("Helvetica", "B", 9)
        self.cell(40, 5, str(data.get("inv_num", "")), align="R")
        self.set_font("Helvetica", "", 9)
        self.set_xy(135, 30)
        self.cell(25, 5, "Due Date:")
        self.set_font("Helvetica", "B", 9)
        self.cell(40, 5, str(data.get("due_date", "")), align="R")
        self.set_font("Helvetica", "", 9)
        self.set_xy(135, 35)
        self.cell(25, 5, "Invoice Date:")
        self.set_font("Helvetica", "B", 9)
        self.cell(40, 5, str(data.get("date", "")), align="R")

        self.set_fill_color(*self.naranja_vivo)
        self.rect(0, 45, 210, 5, "F")
        self.set_fill_color(*self.azul_vivo)
        self.rect(0, 45, 8, 5, "F")

        self.set_xy(15, 58)
        self.set_font("Helvetica", "B", 11)
        self.set_text_color(*self.naranja_vivo)
        self.cell(80, 6, "INVOICE TO:")
        self.set_xy(15, 65)
        self.set_font("Helvetica", "B", 14)
        self.set_text_color(*self.azul_vivo)
        self.cell(90, 7, str(data.get("client_name", "")).upper())
        self.set_xy(15, 73)
        self.set_font("Helvetica", "", 10)
        self.set_text_color(35, 35, 35)
        self.multi_cell(90, 5, str(data.get("project_addr", "")))

        self.set_xy(120, 58)
        self.set_font("Helvetica", "B", 11)
        self.set_text_color(*self.azul_vivo)
        self.cell(80, 6, "PAYMENT INFORMATION")
        self.set_draw_color(*self.naranja_vivo)
        self.line(120, 65, 170, 65)
        self.set_xy(120, 68)
        self.set_font("Helvetica", "", 9)
        self.set_text_color(35, 35, 35)
        self.cell(30, 5, "Payable to:")
        self.set_font("Helvetica", "B", 9)
        self.cell(50, 5, str(data.get("payable_to", "Henrry Perez")))
        self.set_xy(120, 75)
        self.set_font("Helvetica", "", 9)
        self.cell(30, 5, "State:")
        self.set_font("Helvetica", "B", 9)
        self.cell(50, 5, str(data.get("state", "N/A")))


def generate_pdf(data, services, addresses):
    address_text = "\n".join(str(a).strip() for a in addresses if str(a).strip())
    pdf = ModernInvoice()
    pdf.add_page()
    header_data = dict(data)
    header_data["project_addr"] = address_text
    pdf.draw_header(header_data)

    # Encabezado de servicios
    table_y = 98
    columns = [("DESCRIPTION", 95), ("UNIT PRICE", 32), ("QTY", 23), ("TOTAL", 40)]
    x = 10
    pdf.set_fill_color(*pdf.azul_vivo)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 9)
    for title, width in columns:
        pdf.set_xy(x, table_y)
        pdf.cell(width, 9, title, border=0, fill=True, align="L" if title == "DESCRIPTION" else "C")
        x += width

    y = table_y + 9
    subtotal = Decimal("0.00")
    for service in services:
        qty = int(service.get("qty", 1))
        price = money(service.get("price", 0))
        line_total = (price * qty).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        subtotal += line_total
        if y > 255:
            pdf.add_page()
            y = 20
        values = [str(service.get("desc", "")), f"${price:,.2f}", str(qty), f"${line_total:,.2f}"]
        x = 10
        pdf.set_font("Helvetica", "", 9)
        pdf.set_text_color(35, 35, 35)
        for (title, width), value in zip(columns, values):
            pdf.set_xy(x, y)
            pdf.cell(width, 9, value[:65], border="B", align="L" if title == "DESCRIPTION" else "C")
            x += width
        y += 9

    tax_rate = Decimal(str(data.get("tax_rate", 0)))
    tax_amount = money(data.get("tax_amount", subtotal * tax_rate / Decimal("100")))
    discount = money(data.get("discount", 0))
    grand_total = money(data.get("grand_total", subtotal - discount + tax_amount))

    totals_y = max(y + 10, 125)
    if totals_y > 235:
        pdf.add_page()
        totals_y = 25
    pdf.set_fill_color(*pdf.gris_fondo)
    pdf.rect(110, totals_y - 2, 90, 34, "F")
    tax_label = (
        f"Tax ({tax_rate}%):"
        if data.get("tax_enabled", tax_rate > 0)
        else "Tax (not applied):"
    )
    rows = [
        ("Sub-total:", f"${subtotal:,.2f}"),
        ("Discount:", f"${discount:,.2f}"),
        (tax_label, f"${tax_amount:,.2f}"),
    ]
    for index, (label, value) in enumerate(rows):
        pdf.set_xy(112, totals_y + index * 7)
        pdf.set_font("Helvetica", "B", 9)
        pdf.set_text_color(90, 90, 90)
        pdf.cell(43, 7, label, align="R")
        pdf.set_text_color(35, 35, 35)
        pdf.cell(43, 7, value, align="R")

    pdf.set_fill_color(*pdf.azul_vivo)
    pdf.rect(110, totals_y + 22, 90, 13, "F")
    pdf.set_xy(112, totals_y + 23)
    pdf.set_font("Helvetica", "B", 12)
    pdf.set_text_color(255, 255, 255)
    pdf.cell(43, 10, "TOTAL:", align="R")
    pdf.cell(43, 10, f"${grand_total:,.2f}", align="R")

    # Garantías personalizadas por factura (antes de Terms and Conditions).
    warranty_y = min(totals_y + 42, 218)
    pdf.set_xy(10, warranty_y)
    pdf.set_font("Helvetica", "B", 10)
    pdf.set_text_color(*pdf.azul_vivo)
    pdf.cell(95, 6, "WARRANTIES")
    pdf.set_xy(10, warranty_y + 7)
    pdf.set_font("Helvetica", "", 7.5)
    pdf.set_text_color(80, 80, 80)
    warranty = str(data.get("warranty_text", "")).strip() or "No warranty specified."
    pdf.multi_cell(95, 4, warranty)

    # Términos generales separados de las garantías.
    terms_y = pdf.get_y() + 5
    pdf.set_xy(10, terms_y)
    pdf.set_font("Helvetica", "B", 10)
    pdf.set_text_color(*pdf.azul_vivo)
    pdf.cell(95, 6, "TERMS AND CONDITIONS")
    pdf.set_xy(10, terms_y + 7)
    pdf.set_font("Helvetica", "", 7.5)
    pdf.set_text_color(80, 80, 80)
    terms = (
                "***WARRANTY BEGINS FROM THE DATE OF THE INVOICE***\n"
        "Please send payment within 30 days of receiving this invoice. There will be a 10% "
        "interest charge per month on late invoice. For installation on a new garage "
        "door, it has a 1-year warranty on factory defects and installation by HENRRY DOORS "
        "we are not responsible for damages or bad manipulation when opening or closing "
        "the garage door And 6 months in Opener"

    )
    pdf.multi_cell(95, 4, terms)

    signature_y = 263
    pdf.set_xy(130, signature_y - 8)
    pdf.set_font("Times", "BI", 15)
    pdf.set_text_color(*pdf.azul_vivo)
    pdf.cell(70, 7, "Henrry Perez", align="C")
    pdf.set_draw_color(*pdf.azul_vivo)
    pdf.line(130, signature_y, 200, signature_y)
    pdf.set_xy(130, signature_y + 2)
    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(100, 100, 100)
    pdf.cell(70, 5, "Administrator", align="C")
    pdf.set_fill_color(*pdf.azul_vivo)
    pdf.rect(0, 282, 210, 15, "F")
    pdf.set_fill_color(*pdf.naranja_vivo)
    pdf.rect(0, 279, 100, 3, "F")
    pdf.rect(170, 279, 40, 3, "F")
    return pdf_bytes(pdf)


def display_pdf(content):
    encoded = base64.b64encode(content).decode("utf-8")
    st.markdown(
        f'<iframe src="data:application/pdf;base64,{encoded}" width="100%" height="700" type="application/pdf"></iframe>',
        unsafe_allow_html=True,
    )

# -----------------------------------------------------------------------------
# INTERFAZ PRINCIPAL
# -----------------------------------------------------------------------------
st.title("🛠️ Henrry's Garage System")
st.caption("Professional invoicing and customer management")

with st.sidebar:
    st.header("⚙️ My Business Info")
    my_address = st.text_input("Address", "31411 Terri Ln, Magnolia, TX 77354")
    my_phone = st.text_input("Phone", "(661) 648-6043")
    my_email = st.text_input("Email", "alemanperez99@gmail.com")
    my_payable = st.text_input("Payable to", "Henrry Perez")

if "address_rows" not in st.session_state:
    st.session_state.address_rows = [""]
if "service_rows" not in st.session_state:
    st.session_state.service_rows = [{"desc": "", "qty": 1, "price": 0.0}]

create_tab, history_tab = st.tabs(["🆕 Create Invoice", "📜 Invoice History"])

with create_tab:
    st.subheader("👤 Invoice & Client Details")
    c1, c2, c3 = st.columns([1, 2, 1])
    inv_no = c1.text_input("Invoice #")
    client_name = c2.text_input("Client Name")
    due_date = c3.date_input("Due Date", value=date.today())

    st.subheader("🧾 Taxes")
    tax_enabled = st.toggle(
        "Apply state tax to this invoice",
        value=True,
        key="tax_enabled",
        help="Desliza el interruptor para activar o desactivar los impuestos.",
    )

    if tax_enabled:
        selected_state = st.selectbox(
            "State Tax",
            list(STATE_TAXES.keys()),
            key="selected_tax_state",
        )
        tax_rate = STATE_TAXES[selected_state]
    else:
        selected_state = "No tax"
        tax_rate = 0.0
        st.caption("Taxes are disabled. No tax will be added to this invoice.")

    st.subheader("🛡️ Guarantees")
    warranty_text = st.text_area(
        "Warranty details for this invoice",
        value=(
            "New garage door installation: 1-year warranty on factory defects "
            "and installation. Garage door opener: 6-month warranty."
        ),
        height=100,
        key="invoice_warranty_text",
        help="Edita este texto para cada factura. Se imprimirá en el PDF antes de Terms and Conditions.",
        placeholder="Write the warranty conditions for this invoice...",
    )

    st.subheader("📍 Project Addresses")
    for i, address in enumerate(list(st.session_state.address_rows)):
        col_input, col_delete = st.columns([0.9, 0.1])
        st.session_state.address_rows[i] = col_input.text_input(
            f"Address {i + 1}", value=address, key=f"address_{i}"
        )
        if col_delete.button("🗑️", key=f"delete_address_{i}"):
            st.session_state.address_rows.pop(i)
            if not st.session_state.address_rows:
                st.session_state.address_rows = [""]
            st.rerun()
    if st.button("➕ Add Address"):
        st.session_state.address_rows.append("")
        st.rerun()

    st.subheader("📦 Services")
    current_total = Decimal("0.00")
    for i, service in enumerate(list(st.session_state.service_rows)):
        d, q, p, delete_col = st.columns([0.50, 0.15, 0.25, 0.10])
        description = d.text_input("Desc", value=service["desc"], key=f"desc_{i}")
        quantity = q.number_input("Qty", min_value=1, value=int(service["qty"]), step=1, key=f"qty_{i}")
        price = p.number_input("Price", min_value=0.0, value=float(service["price"]), step=1.0, format="%.2f", key=f"price_{i}")
        st.session_state.service_rows[i] = {"desc": description, "qty": quantity, "price": price}
        current_total += money(price) * int(quantity)
        if delete_col.button("🗑️", key=f"delete_service_{i}"):
            st.session_state.service_rows.pop(i)
            if not st.session_state.service_rows:
                st.session_state.service_rows = [{"desc": "", "qty": 1, "price": 0.0}]
            st.rerun()

    if st.button("➕ Add Service"):
        st.session_state.service_rows.append({"desc": "", "qty": 1, "price": 0.0})
        st.rerun()

    current_total = money(current_total)
    tax_amount = (
        money(current_total * Decimal(str(tax_rate)) / Decimal("100"))
        if tax_enabled
        else Decimal("0.00")
    )
    grand_total = money(current_total + tax_amount)

    tax_summary = (
        f"**Tax ({tax_rate}% - {selected_state}):** ${tax_amount:,.2f}"
        if tax_enabled
        else "**Tax:** Not applied ($0.00)"
    )
    st.info(
        f"**Subtotal:** ${current_total:,.2f}\n\n"
        f"{tax_summary}\n\n"
        f"### Total Final: ${grand_total:,.2f}"
    )

    st.markdown("---")
    if st.button("💾 SAVE & GENERATE PDF", type="primary"):
        try:
            if not inv_no.strip():
                st.error("Ingresa el número de factura.")
            elif not client_name.strip():
                st.error("Ingresa el nombre del cliente.")
            else:
                services_to_save = normalize_services(st.session_state.service_rows)
                if not services_to_save:
                    st.error("Agrega al menos un servicio con descripción.")
                else:
                    invoice_date = datetime.now().strftime("%m/%d/%Y")
                    all_addresses = " | ".join(a.strip() for a in st.session_state.address_rows if a.strip())
                    with conn.session as session:
                        result = session.execute(
                            text("""
                                INSERT INTO invoices (
                                    inv_num, cliente, project_addr, total_amount,
                                    tax_rate, tax_amount, total_with_tax, state, fecha_hoy
                                ) VALUES (
                                    :inv, :client, :project, :subtotal,
                                    :tax_rate, :tax_amount, :total, :state, :invoice_date
                                ) RETURNING id
                            """),
                            {
                                "inv": inv_no.strip(),
                                "client": client_name.strip(),
                                "project": all_addresses,
                                "subtotal": float(current_total),
                                "tax_rate": float(tax_rate),
                                "tax_amount": float(tax_amount),
                                "total": float(grand_total),
                                "state": selected_state,
                                "invoice_date": invoice_date,
                            },
                        )
                        invoice_id = result.scalar_one()
                        for service in services_to_save:
                            session.execute(
                                text("""
                                    INSERT INTO invoice_items (invoice_id, description, quantity, unit_price)
                                    VALUES (:invoice_id, :description, :quantity, :unit_price)
                                """),
                                {
                                    "invoice_id": invoice_id,
                                    "description": service["desc"],
                                    "quantity": service["qty"],
                                    "unit_price": service["price"],
                                },
                            )
                        session.commit()

                    invoice_data = {
                        "address": my_address,
                        "phone": my_phone,
                        "email": my_email,
                        "client_name": client_name.strip(),
                        "inv_num": inv_no.strip(),
                        "date": invoice_date,
                        "due_date": due_date.strftime("%m/%d/%Y"),
                        "payable_to": my_payable,
                        "warranty_text": warranty_text.strip(),
                        "state": selected_state,
                        "tax_enabled": tax_enabled,
                        "tax_rate": tax_rate,
                        "tax_amount": float(tax_amount),
                        "grand_total": float(grand_total),
                    }
                    generated = generate_pdf(invoice_data, services_to_save, st.session_state.address_rows)
                    st.session_state.last_invoice_pdf = generated
                    st.session_state.last_invoice_name = f"Invoice_{inv_no.strip()}.pdf"
                    st.success("Invoice saved successfully.")
        except Exception as exc:
            st.error(f"Error saving invoice: {exc}")

    if st.session_state.get("last_invoice_pdf"):
        st.download_button(
            "📥 Download PDF",
            data=st.session_state.last_invoice_pdf,
            file_name=st.session_state.get("last_invoice_name", "Invoice.pdf"),
            mime="application/pdf",
        )
        st.subheader("📄 Preview")
        display_pdf(st.session_state.last_invoice_pdf)

# -----------------------------------------------------------------------------
# HISTORIAL DE FACTURAS
# -----------------------------------------------------------------------------
with history_tab:
    st.subheader("📜 Saved Invoices")
    search_text = st.text_input("Search by invoice number or client", key="history_search")
    try:
        with conn.session as session:
            result = session.execute(text("""
                SELECT id, inv_num, cliente, total_amount, tax_rate, tax_amount,
                       total_with_tax, state, fecha_hoy, project_addr
                FROM invoices
                ORDER BY id DESC
            """))
            history_df = pd.DataFrame(result.fetchall(), columns=result.keys())

        if not history_df.empty:
            if search_text.strip():
                query_value = search_text.strip().lower()
                mask = (
                    history_df["inv_num"].astype(str).str.lower().str.contains(query_value, na=False)
                    | history_df["cliente"].astype(str).str.lower().str.contains(query_value, na=False)
                )
                history_df = history_df[mask]

            if history_df.empty:
                st.info("No invoices match your search.")
            else:
                for _, row in history_df.iterrows():
                    with st.expander(f"📅 {row['fecha_hoy']} | Inv: {row['inv_num']} | Client: {row['cliente']}"):
                        total_value = row.get("total_with_tax")
                        if pd.isna(total_value):
                            total_value = row.get("total_amount", 0)
                        st.write(f"**Total:** ${float(total_value or 0):,.2f}")
                        st.write(f"**Addresses:** {row.get('project_addr') or ''}")
                        if st.button(f"Re-Generate PDF #{row['inv_num']}", key=f"regenerate_{row['id']}"):
                            try:
                                with conn.session as session:
                                    items_result = session.execute(
                                        text("""
                                            SELECT description, quantity, unit_price
                                            FROM invoice_items
                                            WHERE invoice_id = :invoice_id
                                            ORDER BY id
                                        """),
                                        {"invoice_id": int(row["id"])},
                                    )
                                    items = [
                                        {"desc": item.description, "qty": int(item.quantity), "price": float(item.unit_price)}
                                        for item in items_result
                                    ]

                                if not items:
                                    st.warning("This invoice has no saved line items.")
                                else:
                                    saved_subtotal = money(row.get("total_amount", 0))
                                    saved_tax_rate = float(row.get("tax_rate") or 0)
                                    saved_tax = money(row.get("tax_amount", 0))
                                    saved_total = money(row.get("total_with_tax", saved_subtotal + saved_tax))
                                    invoice_data = {
                                        "address": my_address,
                                        "phone": my_phone,
                                        "email": my_email,
                                        "client_name": str(row["cliente"]),
                                        "inv_num": str(row["inv_num"]),
                                        "date": format_date(row["fecha_hoy"]),
                                        # La tabla original no almacena due_date; se muestra la fecha de factura.
                                        "due_date": format_date(row["fecha_hoy"]),
                                        "payable_to": my_payable,
                                        "warranty_text": "",
                                        "state": str(row.get("state") or "N/A"),
                                        "tax_rate": saved_tax_rate,
                                        "tax_amount": float(saved_tax),
                                        "grand_total": float(saved_total),
                                    }
                                    addresses = str(row.get("project_addr") or "").split(" | ")
                                    regenerated = generate_pdf(invoice_data, items, addresses)
                                    st.download_button(
                                        "📥 Download regenerated PDF",
                                        data=regenerated,
                                        file_name=f"Invoice_{row['inv_num']}.pdf",
                                        mime="application/pdf",
                                        key=f"download_regenerated_{row['id']}",
                                    )
                            except Exception as exc:
                                st.error(f"Error regenerating invoice: {exc}")
        else:
            st.info("No invoices found.")
    except Exception as exc:
        st.error(f"Error loading history: {exc}")
        st.caption("Verifica que la conexión de Neon y las tablas invoices e invoice_items estén configuradas.")
