import pytest
from defusedxml.common import DefusedXmlException

from plugins.ingestors.cap_alerts import LIMIT, proposal

DOCUMENT = """<alert xmlns="urn:oasis:names:tc:emergency:cap:1.2">
  <identifier>fixture-12</identifier>
  <sender>fixtures@example.org</sender>
  <sent>2026-03-10T07:50:00+03:00</sent>
  <status>Actual</status><msgType>Alert</msgType><scope>Public</scope>
  <info>
    <language>ru-RU</language><category>Fire</category><event>Пожар</event>
    <urgency>Immediate</urgency><severity>Severe</severity><certainty>Observed</certainty>
    <expires>2026-03-10T09:00:00+03:00</expires>
    <headline>Вымышленный факт для проверки интеграции.</headline>
    <web>https://notice.example.org/1</web>
    <area><areaDesc>Тестовая область</areaDesc></area>
  </info>
</alert>"""
SECOND = "https://other.example.net/2"


def test_cap_can_only_propose(client, web, clock):
    candidate = proposal(DOCUMENT.encode(), SECOND, "fire", clock.now)
    assert candidate["expires_at"] == "2026-03-10T06:00:00+00:00"
    assert candidate["area"] == "Тестовая область"
    assert candidate["corroboration"] == SECOND
    assert client.post("/alerts", json=candidate).json()["status"] == "pending"
    assert web.get("/reader/alerts").json() == {"alerts": []}
    assert client.post("/alerts/verified", json=candidate).status_code == 403
    assert not client.get("/digest/status").json()["issued"]


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("Actual", "Test"),
        ("Actual", "Exercise"),
        ("Public", "Restricted"),
        ("Alert", "Cancel"),
        ("Alert", "Update"),
        ("Observed", "Likely"),
        ("Immediate", "Expected"),
        ("Severe", "Moderate"),
        ("09:00:00+03:00", "07:59:00+03:00"),
        ("09:00:00+03:00", "09:00:00"),
        ("07:50:00+03:00", "08:05:00+03:00"),
        ("<expires>", "<onset>2026-03-10T08:30:00+03:00</onset><expires>"),
        ("</info>", "</info><info/>"),
        ("</area>", "</area><area/>"),
        ("https://notice", "http://notice"),
        ("https://notice.example.org", "https://other.example.net"),
    ],
)
def test_ignore_ineligible_alerts(old, new, clock):
    with pytest.raises(ValueError):
        proposal(DOCUMENT.replace(old, new).encode(), SECOND, "fire", clock.now)


def test_refuse_doctype_and_large_files(clock):
    with pytest.raises(DefusedXmlException):
        proposal(("<!DOCTYPE alert>" + DOCUMENT).encode(), SECOND, "fire", clock.now)
    with pytest.raises(ValueError):
        proposal(b" " * (LIMIT + 1), SECOND, "fire", clock.now)
