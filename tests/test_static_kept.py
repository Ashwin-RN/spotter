"""How long a browser keeps a file of /static (contract signed-in-look.md, decision 20): a year under its own version, else an hour."""
import re

import pytest

from app import site, web
from tests.test_web import client, seam, web_client  # noqa: F401 - fixtures

YEAR = "public, max-age=31536000, immutable"


def kept(client, address: str) -> str:
    answer = client.get(address)
    assert answer.status_code == 200 and answer.headers["x-content-type-options"] == "nosniff", address
    return answer.headers["cache-control"]


@pytest.mark.parametrize("address", [*site.FILES.values(), web.style_href()])
def test_each_sheet_and_script_is_kept_a_year_under_its_own_version(client, address):
    assert re.search(r"\?v=[0-9a-f]{12}$", address) and kept(client, address) == YEAR


def test_every_other_address_is_kept_an_hour(client):
    tabs, sheet = site.FILES["tabs.js"], site.FILES["signed-in.css"]
    plain, version = tabs.split("?v=")
    others = [plain, f"{plain}?v=", f"{plain}?v={sheet.split('?v=')[1]}", f"{plain}?v={version[:-1]}", f"{plain}?w={version}",
              "/static/favicon.ico", "/static/site/fonts/dm-sans.woff2?v=1"]
    assert {address: kept(client, address) for address in others} == dict.fromkeys(others, "public, max-age=3600")


def test_a_file_asked_for_again_is_told_the_same(client):
    tag = client.get(site.FILES["tabs.js"]).headers["etag"]
    again = client.get(site.FILES["tabs.js"], headers={"If-None-Match": tag})
    assert again.status_code == 304 and again.headers["cache-control"] == YEAR


def test_a_missing_file_has_no_year(client):
    missing = client.get("/static/site/none.css?v=None")
    assert missing.status_code == 404 and "max-age" not in missing.headers.get("cache-control", "")
