from decimal import Decimal

from app.main import templates


def test_sla_balance():
    balance = templates.env.get_template("sla.html").module.balance
    for value, label, duration in [
        ("1", "Осталось", "00:00:01"),
        ("0.9", "Осталось", "менее 1 с"),
        ("0.000001", "Осталось", "менее 1 с"),
        ("0", "Просрочен", "00:00:00"),
        ("-0.000001", "Просрочен", "менее 1 с"),
        ("-0.9", "Просрочен", "менее 1 с"),
        ("-1", "Просрочен", "00:00:01"),
        ("-3601", "Просрочен", "01:00:01"),
    ]:
        for mode, reason in [
            ("counted", ""), ("closed", "Учёт завершён"),
            ("cc_wait", "Пауза КЦ"), ("mi_master_wait", "Ожидает завершения мастера"),
        ]:
            html = balance(dict(remaining=Decimal(value), mode=mode))
            assert label in html and duration in html and reason in html
            assert "−00:00:00" not in html
            assert ("sla-mode" in html) == (mode != "counted")
