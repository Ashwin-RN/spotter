"""What every card tells a chat app of itself: its home is the site, and it asks no outside address for anything."""
from tests.test_card_hook import ask  # noqa: F401 - fixture
from tests.test_rebirth_memory import switched  # noqa: F401 - fixture
from tests.test_web import SITE, seam, web_client  # noqa: F401 - fixtures

SAYS = {"prefersBorder": False, "domain": SITE, "csp": {"connectDomains": [], "resourceDomains": []}}


def test_every_card_s_page_names_the_site_as_its_home_and_no_outside_address(ask):  # noqa: F811
    send = ask(cards=True)
    listed = send("resources/list")["resources"] + send("resources/templates/list")["resourceTemplates"]
    cards = {one.get("uri") or one["uriTemplate"]: one["_meta"]["ui"] for one in listed if one["mimeType"].endswith("profile=mcp-app")}
    assert cards and all(says == SAYS for says in cards.values()), cards
    for address in cards:
        [held] = send("resources/read", uri=address.replace("{build}", "0123456789"))["contents"]
        assert held["_meta"]["ui"] == SAYS, address
