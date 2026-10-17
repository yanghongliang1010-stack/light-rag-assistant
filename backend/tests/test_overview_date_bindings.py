"""公开日期检查；不连接正式数据库，不打印经营行。"""

import unittest
from contextlib import contextmanager
from datetime import date
from types import SimpleNamespace

from app.creative_contract import CreativeError
from app.overview_service import OverviewService
from sqlalchemy.dialects import postgresql


class OverviewDateTests(unittest.TestCase):
    def test_date_filters_use_date_bindings_and_explicit_fact_joins(self):
        statements = []

        class Engine:
            @contextmanager
            def connect(self):
                yield self

            def execute(self, statement):
                statements.append(statement)
                return self

            def mappings(self):
                return self

            def all(self):
                return []

        service = OverviewService(SimpleNamespace(demo=False, engine=Engine()))
        self.assertEqual(service._orders("2026-10-01", "2026-10-14"), [])
        compiled = statements[0].compile(dialect=postgresql.dialect())
        dates = [value for value in compiled.params.values() if isinstance(value, date)]
        self.assertEqual(dates, [date(2026, 10, 1), date(2026, 10, 14)])
        self.assertIn("order_detail_fact JOIN product", str(compiled))
        self.assertIn(
            "data_version.data_version_id = order_detail_fact.data_version_id", str(compiled)
        )

    def test_bad_dates_and_reverse_range_are_rejected_before_query(self):
        service = OverviewService(SimpleNamespace(demo=False, engine=None))
        for bounds in [("invalid", ""), ("2026-10-14", "2026-10-01")]:
            with self.assertRaises(CreativeError):
                service._orders(*bounds)
