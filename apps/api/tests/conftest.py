"""Shared pytest fixtures.

There is deliberately no in-memory-SQLite session fixture here. An earlier one
existed but could never have worked: ``Base.metadata.create_all`` cannot render
``JSONB`` or ``postgresql.UUID`` on SQLite, so it raised ``CompileError`` on the
first table that used them. No test ever requested it, so nothing surfaced.

Anything needing a real session should run against Postgres — see the
``alembic upgrade/downgrade`` step in ``.github/workflows/ci.yml``, which stands
one up as a service container. Everything currently under ``tests/`` is
deliberately unit-level and needs no database at all.
"""
