
import pytest

from sqlalchemy import text
from sqlalchemy.exc import OperationalError


def test_independent_database_connections(test_engine):

    with test_engine.connect() as first:
        with test_engine.connect() as second:

            first_pid = first.scalar(
                text("SELECT pg_backend_pid()")
            )

            second_pid = second.scalar(
                text("SELECT pg_backend_pid()")
            )

            assert first_pid != second_pid


def test_postgresql_row_lock_blocks_second_writer(
    test_engine,
):

    with test_engine.begin() as connection:

        connection.execute(text("""
            CREATE TABLE engineos_lock_test (
                id INTEGER PRIMARY KEY,
                value INTEGER NOT NULL
            )
        """))

        connection.execute(text("""
            INSERT INTO engineos_lock_test
            VALUES (1, 100)
        """))

    try:

        with test_engine.connect() as first:
            with test_engine.connect() as second:

                first_transaction = first.begin()

                try:

                    first.execute(text("""
                        SELECT id
                        FROM engineos_lock_test
                        WHERE id = 1
                        FOR UPDATE
                    """))

                    second.execute(text("""
                        SET LOCAL lock_timeout = '500ms'
                    """))

                    with pytest.raises(
                        OperationalError
                    ) as error:

                        second.execute(text("""
                            UPDATE engineos_lock_test
                            SET value = 200
                            WHERE id = 1
                        """))

                    assert (
                        error.value.orig.sqlstate
                        == "55P03"
                    )

                    second.rollback()

                finally:
                    first_transaction.rollback()

                second.execute(text("""
                    UPDATE engineos_lock_test
                    SET value = 300
                    WHERE id = 1
                """))

                second.commit()

                result = second.scalar(text("""
                    SELECT value
                    FROM engineos_lock_test
                    WHERE id = 1
                """))

                assert result == 300

    finally:

        with test_engine.begin() as connection:

            connection.execute(text("""
                DROP TABLE IF EXISTS engineos_lock_test
            """))
