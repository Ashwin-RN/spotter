"""The token that proves to OpenAI that the site is its maker's: served as it is, and not there until it is set."""
import pytest

from tests.test_robots_and_sitemap import NO_ADDRESS
from tests.test_web import client, seam, web_client  # noqa: F401 - fixtures

PATH = "/.well-known/openai-apps-challenge"


@pytest.mark.parametrize("extra", [{}, NO_ADDRESS], ids=["with sign-in", "no server address"])
def test_the_token_is_served_as_it_is_and_only_when_set(web_client, extra):  # noqa: F811
    r = web_client(openai_challenge="made-up-token", **extra).get(PATH)
    assert (r.status_code, r.text, r.headers["content-type"]) == (200, "made-up-token", "text/plain; charset=utf-8")
    assert web_client(**extra).get(PATH).status_code == 404
