from decimal import Decimal, InvalidOperation
from uuid import UUID

from sqlalchemy import text

from database.tenant import business_connection


ALLOWED_PAYMENT_METHODS = {
    "Cash",
    "UPI",
    "Card",
    "Bank Transfer",
    "Other",
}


def _validate_business_id(business_id):
    try:
        return UUID(str(business_id))
    except (ValueError, TypeError, AttributeError):
        raise ValueError("A valid business context is required.")


def _validate_expense(
    category,
    amount,
    payment_method,
    description="",
    notes="",
):
    category = category.strip() if category else ""

    if not category:
        raise ValueError("Expense category is required.")

    try:
        amount = Decimal(str(amount))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError("Enter a valid expense amount.")

    if not amount.is_finite() or amount <= 0:
        raise ValueError(
            "Expense amount must be greater than zero."
        )

    if payment_method not in ALLOWED_PAYMENT_METHODS:
        raise ValueError("Select a valid payment method.")

    description = description.strip() if description else None
    notes = notes.strip() if notes else None

    return category, amount, description, notes


def get_expenses(
    business_id,
    search="",
    category="All",
    start_date=None,
    end_date=None,
):
    """Fetch expenses belonging exclusively to one business."""

    business_id = _validate_business_id(business_id)

    query = """
        SELECT
            id,
            expense_date,
            category,
            description,
            amount,
            payment_method,
            notes
        FROM public.expenses
        WHERE business_id = CAST(:business_id AS UUID)
    """

    params = {
        "business_id": str(business_id),
    }

    if search and search.strip():
        query += """
            AND (
                category ILIKE :search
                OR COALESCE(description, '') ILIKE :search
                OR COALESCE(notes, '') ILIKE :search
            )
        """

        params["search"] = f"%{search.strip()}%"

    if category and category != "All":
        query += " AND category = :category"
        params["category"] = category

    if start_date:
        query += " AND expense_date >= :start_date"
        params["start_date"] = start_date

    if end_date:
        query += " AND expense_date < :end_date"
        params["end_date"] = end_date

    query += " ORDER BY expense_date DESC, id DESC"

    with business_connection(business_id) as connection:
        rows = connection.execute(
            text(query),
            params,
        ).mappings().all()

    return [dict(row) for row in rows]


def get_expense_categories(business_id):
    """Return categories used by the selected business."""

    business_id = _validate_business_id(business_id)

    query = text("""
        SELECT DISTINCT category
        FROM public.expenses
        WHERE business_id = CAST(:business_id AS UUID)
        ORDER BY category
    """)

    with business_connection(business_id) as connection:
        rows = connection.execute(
            query,
            {"business_id": str(business_id)},
        ).scalars().all()

    return list(rows)


def add_expense(
    business_id,
    category,
    amount,
    description="",
    expense_date=None,
    payment_method="Cash",
    notes="",
):
    """Create an expense for a specific business."""

    business_id = _validate_business_id(business_id)

    (
        category,
        amount,
        description,
        notes,
    ) = _validate_expense(
        category,
        amount,
        payment_method,
        description,
        notes,
    )

    query = text("""
        INSERT INTO public.expenses (
            business_id,
            expense_date,
            category,
            description,
            amount,
            payment_method,
            notes
        )
        VALUES (
            CAST(:business_id AS UUID),
            COALESCE(
                CAST(:expense_date AS TIMESTAMPTZ),
                NOW()
            ),
            :category,
            :description,
            :amount,
            :payment_method,
            :notes
        )
        RETURNING id
    """)

    params = {
        "business_id": str(business_id),
        "expense_date": expense_date,
        "category": category,
        "description": description,
        "amount": amount,
        "payment_method": payment_method,
        "notes": notes,
    }

    with business_connection(business_id) as connection:
        expense_id = connection.execute(
            query,
            params,
        ).scalar_one()

    return expense_id


def update_expense(
    business_id,
    expense_id,
    category,
    amount,
    description="",
    expense_date=None,
    payment_method="Cash",
    notes="",
):
    """Update an expense belonging to a specific business."""

    business_id = _validate_business_id(business_id)

    (
        category,
        amount,
        description,
        notes,
    ) = _validate_expense(
        category,
        amount,
        payment_method,
        description,
        notes,
    )

    query = text("""
        UPDATE public.expenses
        SET
            expense_date = COALESCE(
                CAST(:expense_date AS TIMESTAMPTZ),
                expense_date
            ),
            category = :category,
            description = :description,
            amount = :amount,
            payment_method = :payment_method,
            notes = :notes
        WHERE
            id = :expense_id
            AND business_id = CAST(:business_id AS UUID)
        RETURNING id
    """)

    params = {
        "business_id": str(business_id),
        "expense_id": expense_id,
        "expense_date": expense_date,
        "category": category,
        "description": description,
        "amount": amount,
        "payment_method": payment_method,
        "notes": notes,
    }

    with business_connection(business_id) as connection:
        updated_id = connection.execute(
            query,
            params,
        ).scalar_one_or_none()

    if updated_id is None:
        raise ValueError("Expense not found.")

    return updated_id


def delete_expense(business_id, expense_id):
    """Delete an expense belonging to a specific business."""

    business_id = _validate_business_id(business_id)

    query = text("""
        DELETE FROM public.expenses
        WHERE
            id = :expense_id
            AND business_id = CAST(:business_id AS UUID)
        RETURNING id
    """)

    with business_connection(business_id) as connection:
        deleted_id = connection.execute(
            query,
            {
                "business_id": str(business_id),
                "expense_id": expense_id,
            },
        ).scalar_one_or_none()

    if deleted_id is None:
        raise ValueError("Expense not found.")

    return deleted_ids