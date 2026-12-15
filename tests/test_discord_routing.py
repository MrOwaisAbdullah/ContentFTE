"""TEN-05: one Discord bot routes each channel/guild to its own site."""
import json

from discord_bot import routing

DEFAULT = routing.Route(site="", spreadsheet="ContentSpark", approval_channel_id=10)


def test_channel_beats_guild_beats_default_and_fields_inherit():
    routes = routing.parse_routes(json.dumps({
        "500": {"site": "acme", "spreadsheet": "Acme Content", "approval_channel_id": "501"},
        "900": {"site": "beta", "search_console_site_url": "sc-domain:beta.test"},
    }), DEFAULT)
    acme = routing.resolve(500, 900, routes, DEFAULT)
    assert acme.site == "acme" and acme.spreadsheet == "Acme Content"
    assert acme.keywords_spreadsheet == "ContentSpark_Keywords"            # not named -> inherited default
    beta = routing.resolve(777, 900, routes, DEFAULT)
    assert beta.site == "beta" and beta.search_console_site_url == "sc-domain:beta.test"
    assert routing.resolve(1, 2, routes, DEFAULT) is DEFAULT
    assert routing.approval_channels([10], routes) == [10, 501]


def test_malformed_config_is_ignored_not_half_applied():
    assert routing.parse_routes("{not json", DEFAULT) == {}
    assert routing.parse_routes('["x"]', DEFAULT) == {}
    routes = routing.parse_routes('{"abc": {"site": "x"}, "12": "nope", "13": {"approval_channel_id": "x1"}}', DEFAULT)
    assert list(routes) == [13] and routes[13].approval_channel_id == 10


def test_workflow_inputs_carry_the_site_only_when_routed():
    assert routing.workflow_inputs("research", DEFAULT) == {"stage": "research"}
    acme = routing.Route(site="acme")
    assert routing.workflow_inputs("edit_post", acme, {"edit_title": "t"}) == \
        {"stage": "edit_post", "site": "acme", "edit_title": "t"}


def test_the_pipeline_workflow_accepts_and_passes_the_site():
    wf = open(".github/workflows/pipeline.yml", encoding="utf-8").read()
    assert "      site:\n" in wf and 'SITE_SLUG: ${{ github.event.inputs.site }}' in wf
    assert '--site "$SITE_SLUG"' in wf
    assert "COPY bot.py jev_helper.py access.py routing.py" in open("discord_bot/Dockerfile", encoding="utf-8").read()
