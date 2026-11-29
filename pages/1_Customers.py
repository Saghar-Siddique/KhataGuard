import streamlit as st
from backend.core import create_customer, get_customers_for_ui, remove_customer, rename_customer

st.set_page_config(page_title="Customers - KhataGuard", page_icon="🧑‍🤝‍🧑", layout="wide")
st.title("🧑‍🤝‍🧑 Customers")
st.caption("Real SQLite database se customers manage karein.")

# Action message carried across the rerun after rename/delete (a plain
# st.success before st.rerun() would vanish on the reload).
if st.session_state.get("cust_message"):
    st.success(st.session_state["cust_message"])
    st.session_state["cust_message"] = ""

with st.expander("➕ Nayi Customer Add Karein", expanded=False):
    with st.form("add_customer_form", clear_on_submit=True):
        c1,c2=st.columns(2)
        name=c1.text_input("Customer ka Naam")
        phone=c2.text_input("Phone Number (optional)")
        submitted=st.form_submit_button("Save Customer",use_container_width=True)
    if submitted:
        try:
            if not name.strip(): raise ValueError("Naam likhna zaroori hai.")
            cid=create_customer(name.strip(), phone.strip() or None)
            st.success(f"{name.strip()} add ho gaya/gayi. ID: {cid}")
            st.rerun()
        except Exception as exc: st.error(f"Customer save nahi hui: {exc}")

search=st.text_input("🔍 Customer Search karein")
try: df=get_customers_for_ui(search=search)
except Exception as exc: st.error(f"Database load nahi hua: {exc}"); st.stop()
if not df: st.info("Koi customer nahi mila.")
for row in df:
    with st.container(border=True):
        c1,c2,c3,c4=st.columns([2,1,1,1])
        c1.markdown(f"**{row['name']}**  \n📞 {row.get('phone') or '—'}")
        c2.metric("Sale",f"Rs. {float(row['total_sale']):,.0f}")
        c3.metric("Outstanding",f"Rs. {float(row['outstanding']):,.0f}")
        if c4.button("Ledger",key=f"cust_ledger_{row['id']}",use_container_width=True):
            st.session_state.selected_customer_id=int(row['id'])
            st.switch_page("pages/3_Ledger.py")
        a1, a2 = st.columns(2)
        if a1.button("✏️ Rename", key=f"cust_rename_btn_{row['id']}", use_container_width=True):
            st.session_state[f"cust_rename_{row['id']}"] = True
        if a2.button("🗑️ Delete", key=f"cust_delete_btn_{row['id']}", use_container_width=True):
            st.session_state[f"cust_delete_{row['id']}"] = True
        if st.session_state.get(f"cust_rename_{row['id']}"):
            with st.form(f"cust_rename_form_{row['id']}"):
                new_name = st.text_input("Naya naam", value=row["name"])
                new_phone = st.text_input("Phone (optional)", value=row.get("phone") or "")
                s1, s2 = st.columns(2)
                save = s1.form_submit_button("Save", use_container_width=True)
                cancel = s2.form_submit_button("Cancel", use_container_width=True)
            if save:
                try:
                    if not new_name.strip():
                        raise ValueError("Naam likhna zaroori hai.")
                    rename_customer(int(row["id"]), new_name.strip(), new_phone.strip() or None)
                    st.session_state[f"cust_rename_{row['id']}"] = False
                    st.session_state["cust_message"] = f"Naam badal gaya: {new_name.strip()}"
                    st.rerun()
                except Exception as exc:
                    st.error(f"Rename nahi hua: {exc}")
            if cancel:
                st.session_state[f"cust_rename_{row['id']}"] = False
                st.rerun()
        if st.session_state.get(f"cust_delete_{row['id']}"):
            st.warning(
                f"'{row['name']}' delete karna hai? Delete sirf tab hoga jab "
                "is ke koi active transactions na hon — warna rok diya jayega."
            )
            d1, d2 = st.columns(2)
            if d1.button("✅ Yes, delete", key=f"cust_delete_yes_{row['id']}", use_container_width=True):
                try:
                    remove_customer(int(row["id"]))
                    st.session_state[f"cust_delete_{row['id']}"] = False
                    st.session_state["cust_message"] = f"'{row['name']}' delete ho gaya."
                    st.rerun()
                except Exception as exc:
                    st.error(f"Delete nahi hua: {exc}")
            if d2.button("Cancel", key=f"cust_delete_no_{row['id']}", use_container_width=True):
                st.session_state[f"cust_delete_{row['id']}"] = False
                st.rerun()
