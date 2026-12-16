from copy import deepcopy
from unittest.mock import Mock

from app.queries import history_changes, detail
from .test_links import TestClient, app, login, begin, post, transaction, mi, link


def test_directory_snapshot():
    store = Mock()
    store.all.return_value = [
        dict(kind="team", id=2, name="Новое название", active=True),
        dict(kind="assignee", id=2, name="Инженер", active=False),
    ]
    delta = {"team": [2, 99], "assignee": [None, 2], "duration_seconds": [3601, 0],
             "Причина": [12, 13], "Номер": ["MI000000000001", "MI000000000002"]}
    events = [{"delta": deepcopy(delta)} for _ in range(100)]
    history_changes(store, events)
    store.all.assert_called_once()
    for event in events:
        assert event["delta"] == delta
        changes = event["changes"]
        assert changes["team"] == ["Новое название (ID 2)", "Нет в справочнике (ID 99)"]
        assert changes["assignee"] == ["Без исполнителя", "Инженер (ID 2, неактивно)"]
        assert changes["duration_seconds"] == ["1 ч 1 с", "0 с"]
        assert changes["Причина"] == ["MI000000000001 (ID 12)", "MI000000000002 (ID 13)"]


def test_history_read_only():
    with TestClient(app) as c:
        login(c, "ivan")
        n = begin(c)
        target = mi(c)
        assert link(c, n, "mass", target) == 200
        assert post(c, target, "impact", impact="medium").status_code == 200

        def snapshot():
            with transaction() as s:
                return s.all("""select e.*, a.attribute_path, a.old_value, a.new_value
                    from incident_event e left join incident_attribute_change a on a.event_id=e.id
                    join incident i on i.id=e.incident_id where i.number in (%s,%s)
                    order by e.id, a.attribute_path""", n, target)

        before = snapshot()
        login(c, "admin")
        for number in (n, target):
            history = c.get("/incidents/" + number).text.split('id="history"')[1]
            assert "на момент просмотра" in history
            assert "Витрина (ID " in history and "Иван Смирнов (ID " in history
            if number == n:
                assert target + " (ID " in history
            else:
                assert "6 ч → 24 ч" in history and "Среднее (ID " in history
        assert before == snapshot()
