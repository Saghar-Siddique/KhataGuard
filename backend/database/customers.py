from .database import get_connection


def normalize_name(name):
    """Collapse whitespace so 'Ahmed   Khan ' and 'ahmed khan' compare equal."""
    return " ".join(str(name).split())


def _name_key(name):
    return normalize_name(name).casefold()


def _assert_name_available(cursor, name, exclude_id=None):
    """Raise ValueError if another customer already has this name."""
    key = _name_key(name)
    cursor.execute("SELECT id, name FROM customers")
    for row in cursor.fetchall():
        if exclude_id is not None and row["id"] == exclude_id:
            continue
        if _name_key(row["name"]) == key:
            raise ValueError(
                f"Customer '{row['name']}' already exists. "
                "Use a different name (e.g. add father's name or area)."
            )


def add_customer(name, phone=None):
    """Add a new customer and return the customer ID."""

    if not name or not name.strip():
        raise ValueError("Customer name cannot be empty.")

    name = normalize_name(name)

    if phone is not None:
        phone = phone.strip()

    connection = get_connection()

    try:
        cursor = connection.cursor()

        _assert_name_available(cursor, name)

        cursor.execute(
            """
            INSERT INTO customers (name, phone)
            VALUES (?, ?)
            """,
            (name, phone)
        )

        connection.commit()

        return cursor.lastrowid

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


def get_customer(customer_id):
    """Get one customer by ID."""

    connection = get_connection()

    try:
        cursor = connection.cursor()

        cursor.execute(
            """
            SELECT id, name, phone, created_at
            FROM customers
            WHERE id = ?
            """,
            (customer_id,)
        )

        return cursor.fetchone()

    finally:
        connection.close()


def get_all_customers():
    """Get all customers."""

    connection = get_connection()

    try:
        cursor = connection.cursor()

        cursor.execute(
            """
            SELECT id, name, phone, created_at
            FROM customers
            ORDER BY name ASC
            """
        )

        return cursor.fetchall()

    finally:
        connection.close()


def update_customer(customer_id, name, phone=None):
    """Update an existing customer."""

    if not name or not name.strip():
        raise ValueError("Customer name cannot be empty.")

    name = normalize_name(name)

    if phone is not None:
        phone = phone.strip()

    connection = get_connection()

    try:
        cursor = connection.cursor()

        _assert_name_available(cursor, name, exclude_id=customer_id)

        cursor.execute(
            """
            UPDATE customers
            SET name = ?, phone = ?
            WHERE id = ?
            """,
            (name, phone, customer_id)
        )

        if cursor.rowcount == 0:
            raise ValueError("Customer not found.")

        connection.commit()

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


def delete_customer(customer_id, actor="owner"):
    """Delete a customer only when they have no active transactions.

    A customer with live (non-voided) entries cannot be deleted — the
    ledger would lose its owner (QA 29 Nov 2026, Minor 3). Voided-only
    history is fine: the entries stay in the ledger as a record. The
    deletion itself is recorded in the audit log.

    Schema note: transactions.customer_id is ON DELETE RESTRICT, so a
    customer with any transaction rows cannot be deleted at all. When
    the guard passes (voided-only history), the voided rows are removed
    together with the customer in the same transaction — their full
    history survives in the audit log (every add/void keeps a
    before/after snapshot there), which is the permanent record.
    """

    connection = get_connection()

    try:
        cursor = connection.cursor()

        cursor.execute(
            """
            SELECT id, name, phone, created_at
            FROM customers
            WHERE id = ?
            """,
            (customer_id,)
        )
        customer = cursor.fetchone()
        if customer is None:
            raise ValueError("Customer not found.")

        cursor.execute(
            """
            SELECT COUNT(*) FROM transactions
            WHERE customer_id = ? AND voided = 0
            """,
            (customer_id,)
        )
        active = int(cursor.fetchone()[0])
        if active:
            raise ValueError(
                f"Customer '{customer['name']}' ke {active} active "
                "transactions hain, is liye delete nahi ho sakta. Pehle "
                "is ki entries void karein (Ledger se Undo)."
            )

        # Voided-only history: remove those rows with the customer (see
        # schema note above); the audit log keeps their snapshots.
        cursor.execute(
            """
            SELECT COUNT(*) FROM transactions
            WHERE customer_id = ? AND voided = 1
            """,
            (customer_id,)
        )
        voided_removed = int(cursor.fetchone()[0])
        if voided_removed:
            cursor.execute(
                """
                DELETE FROM transactions
                WHERE customer_id = ? AND voided = 1
                """,
                (customer_id,)
            )

        cursor.execute(
            """
            DELETE FROM customers
            WHERE id = ?
            """,
            (customer_id,)
        )

        if cursor.rowcount == 0:
            raise ValueError("Customer not found.")

        from .audit import insert_audit

        insert_audit(
            cursor,
            actor=actor,
            action="delete_customer",
            transaction_id=None,
            customer_id=customer_id,
            before=dict(customer),
            note=(
                f"Customer '{customer['name']}' deleted "
                f"(no active transactions; {voided_removed} voided "
                "entries removed with the customer, history in audit log)."
            ),
        )

        connection.commit()

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()
