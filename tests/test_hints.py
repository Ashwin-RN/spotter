"""What each function in the list says it can do, which a chat app reads before it asks the person: over every function there is."""
from tests.conftest import sign
from tests.test_mcp import tool_list

ONLY_ADD = {"write_log", "import_entries"}


def test_a_function_only_reads_or_says_destructive_unless_it_is_one_that_only_adds(http):
    for tool in tool_list(http, sign()):
        says = tool["annotations"]
        assert says["readOnlyHint"] + says["destructiveHint"] + (tool["name"] in ONLY_ADD) == 1, (tool["name"], says)
