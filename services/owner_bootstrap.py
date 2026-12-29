import logging

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from database.db import SessionLocal
from database.identity_models import (
    Business,
    BusinessMembership,
    User,
)


logger = logging.getLogger(__name__)


# ============================================================
# CONFIGURATION
# ============================================================

INITIAL_OWNER_EMAIL = "sristi2work@gmail.com"

INITIAL_BUSINESS_SLUG = "vastraya"

OWNER_ROLE = "owner"

ACTIVE_STATUS = "active"


# ============================================================
# CUSTOM EXCEPTION
# ============================================================

class OwnerBootstrapError(Exception):
    """Raised when initial owner assignment fails."""


# ============================================================
# ADVISORY LOCK
# ============================================================

def _acquire_owner_bootstrap_lock(session):
    """
    Acquire a PostgreSQL transaction-level advisory lock.

    This prevents simultaneous initial-owner assignments
    without requiring UPDATE permission on the businesses table.

    The lock is automatically released when the transaction
    commits or rolls back.
    """

    lock_key = (
        f"vyntora:initial-owner:{INITIAL_BUSINESS_SLUG}"
    )

    session.execute(
        text("""
            SELECT pg_advisory_xact_lock(
                hashtextextended(:lock_key, 0)
            )
        """),
        {
            "lock_key": lock_key
        }
    )


# ============================================================
# VALIDATE INITIAL OWNER
# ============================================================

def _validate_initial_owner(user):
    """
    Validate the account eligible for initial owner assignment.
    """

    if user is None:
        raise OwnerBootstrapError(
            "User account was not found."
        )

    normalized_email = (
        user.email.strip().lower()
        if user.email
        else ""
    )

    if normalized_email != INITIAL_OWNER_EMAIL.lower():
        raise OwnerBootstrapError(
            "This account is not authorized for initial owner setup."
        )

    if not user.is_active:
        raise OwnerBootstrapError(
            "The user account is inactive."
        )

    if user.email_verified_at is None:
        raise OwnerBootstrapError(
            "Email verification is required before owner assignment."
        )


# ============================================================
# INITIAL OWNER ASSIGNMENT
# ============================================================

def assign_initial_owner_in_session(session, user):
    """
    Assign the initial owner membership inside an existing
    database transaction.

    IMPORTANT:
    - Does not create a new transaction.
    - Does not commit independently.
    - Uses the caller's existing SQLAlchemy session.
    - Safe to call from email verification workflow.
    """

    # --------------------------------------------------------
    # 1. VALIDATE USER
    # --------------------------------------------------------

    _validate_initial_owner(user)

    # --------------------------------------------------------
    # 2. ACQUIRE ADVISORY LOCK
    # --------------------------------------------------------

    _acquire_owner_bootstrap_lock(session)

    # --------------------------------------------------------
    # 3. FETCH INITIAL BUSINESS
    # --------------------------------------------------------

    business = session.scalar(
        select(Business).where(
            Business.slug == INITIAL_BUSINESS_SLUG
        )
    )

    if business is None:
        raise OwnerBootstrapError(
            "Initial business configuration was not found."
        )

    if business.status != ACTIVE_STATUS:
        raise OwnerBootstrapError(
            "Initial business is not active."
        )

    # --------------------------------------------------------
    # 4. CHECK EXISTING ACTIVE OWNER
    # --------------------------------------------------------

    existing_owner = session.scalar(
        select(BusinessMembership).where(
            BusinessMembership.business_id == business.id,
            BusinessMembership.role == OWNER_ROLE,
            BusinessMembership.status == ACTIVE_STATUS,
        )
    )

    if existing_owner is not None:

        # Same user attempting verification again.
        # Treat this as an idempotent operation.

        if existing_owner.user_id == user.id:
            return existing_owner

        # Another active owner already exists.

        raise OwnerBootstrapError(
            "An initial owner has already been assigned."
        )

    # --------------------------------------------------------
    # 5. CHECK EXISTING MEMBERSHIP
    # --------------------------------------------------------

    existing_membership = session.scalar(
        select(BusinessMembership).where(
            BusinessMembership.business_id == business.id,
            BusinessMembership.user_id == user.id,
        )
    )

    if existing_membership is not None:

        if (
            existing_membership.role == OWNER_ROLE
            and existing_membership.status == ACTIVE_STATUS
        ):
            return existing_membership

        raise OwnerBootstrapError(
            "This user already has a membership in the initial business."
        )

    # --------------------------------------------------------
    # 6. CREATE INITIAL OWNER MEMBERSHIP
    # --------------------------------------------------------

    membership = BusinessMembership(
        business_id=business.id,
        user_id=user.id,
        role=OWNER_ROLE,
        status=ACTIVE_STATUS,
    )

    session.add(membership)

    # Ensure database constraints are checked before returning.

    session.flush()

    logger.info(
        "Initial owner membership created for business %s.",
        INITIAL_BUSINESS_SLUG,
    )

    return membership


# ============================================================
# STANDALONE INITIAL OWNER ASSIGNMENT
# ============================================================

def assign_initial_owner(user_id):
    """
    Assign the initial owner membership using a new database
    session and transaction.

    This is a convenience wrapper.

    The caller may pass a user UUID or an already-loaded User
    object.

    Returns:
        BusinessMembership object.
    """

    try:

        with SessionLocal(expire_on_commit=False) as session:

            with session.begin():

                # --------------------------------------------
                # FETCH USER IF UUID WAS PROVIDED
                # --------------------------------------------

                if isinstance(user_id, User):

                    user = user_id

                else:

                    user = session.scalar(
                        select(User).where(
                            User.id == user_id
                        )
                    )

                if user is None:
                    raise OwnerBootstrapError(
                        "User account was not found."
                    )

                # --------------------------------------------
                # ASSIGN OWNER
                # --------------------------------------------

                membership = assign_initial_owner_in_session(
                    session,
                    user,
                )

                session.flush()

            return membership

    except OwnerBootstrapError:
        raise

    except IntegrityError as error:

        logger.exception(
            "Database constraint prevented initial owner assignment."
        )

        raise OwnerBootstrapError(
            "Initial owner assignment failed because of a database constraint."
        ) from error

    except SQLAlchemyError as error:

        logger.exception(
            "Database error during initial owner assignment."
        )

        raise OwnerBootstrapError(
            "A database error occurred during initial owner assignment."
        ) from error