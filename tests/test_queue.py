from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from .test_registration import TestClient, app, create, login, post, transaction


def test_invalid_filters():
    with TestClient(app) as c:
        assert c.get("/incidents?page=abc").status_code == 401
        login(c, "ivan")
        for query, message in [
            ("page=abc", "Номер страницы"),
            ("page=0", "Номер страницы"),
            ("page=-1", "Номер страницы"),
            ("page=" + "9" * 24, "Номер страницы"),
            ("start=2026-02-30", "Начальная дата неверна"),
            ("end=bad", "Конечная дата неверна"),
            ("person=abc", "исполнителя"),
            ("late=false", "флажка"),
            ("start=2026-12-02&end=2026-12-01", "позже конечной"),
        ]:
            r = c.get("/incidents?status=assigned&number=MI000000000001&" + query)
            assert r.status_code == 422 and message in r.text
            assert 'value="assigned" selected' in r.text
            assert 'value="MI000000000001"' in r.text
            assert "Сохранение отклонено" not in r.text
            assert "условиям нет" not in r.text
        assert c.get("/incidents?status=bad").status_code == 422
        empty = c.get("/incidents?number=INC999999999999")
        assert empty.status_code == 200 and "условиям нет" in empty.text


def test_utc_day_and_combined_filters():
    with TestClient(app) as c:
        login(c, "ivan")
        day = datetime(2026, 10, 13, tzinfo=UTC)
        with patch("app.services.now", return_value=day):
            first = create(c)
            assert post(c, first, "take").status_code == 200
        with patch("app.services.now", return_value=day + timedelta(days=1)):
            following = create(c)
        with transaction() as s:
            uid = s.value("select id from app_user where login='ivan'")
        filters = dict(start="2026-10-13", end="2026-10-13")
        def find(number, **extra):
            r = c.get("/incidents", params=dict(filters, number=number, **extra))
            assert r.status_code == 200
            return f'/incidents/{number}?' in r.text

        with patch("app.queries.now", return_value=day + timedelta(days=2)):
            assert find(first, status="in_progress", person=uid, late="on")
            assert not find(first, status="assigned")
            assert not find(following)
            filters["end"] = "9999-12-31"
            assert find(following)
