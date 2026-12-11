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
