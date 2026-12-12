from agent.session import turn_limits


def test_local_turn_uses_the_configured_caps():
    limits = turn_limits.resolve_turn_limits(
        provider_type="local",
        online_selection=None,
        max_rounds=15,
        max_calls=60,
    )

    assert limits.rounds == 15
    assert limits.calls == 60
    assert limits.enforced is True
    assert limits.instruction() == "At most 15 tool rounds and 60 tool calls. "
    assert "tool-call limit was reached" in limits.stop_message()


def test_online_turn_follows_the_consent_choice():
    consented = turn_limits.resolve_turn_limits(
        provider_type="online",
        online_selection={"enforce_tool_call_limits": True},
        max_rounds=15,
        max_calls=60,
    )
    declined = turn_limits.resolve_turn_limits(
        provider_type="online",
        online_selection={"enforce_tool_call_limits": False},
        max_rounds=15,
        max_calls=60,
    )

    assert consented.enforced is True
    assert declined.enforced is False
    assert declined.rounds is None
    assert declined.calls is None


def test_online_turn_without_a_selection_is_uncapped():
    limits = turn_limits.resolve_turn_limits(
        provider_type="online",
        online_selection=None,
        max_rounds=15,
        max_calls=60,
    )

    assert limits.enforced is False
    assert (
        limits.instruction() == "Tool rounds and total tool-call count are uncapped. "
    )
    assert "time budget" in limits.stop_message()


def test_a_skill_lowers_the_round_cap():
    limits = turn_limits.resolve_turn_limits(
        provider_type="local",
        online_selection=None,
        max_rounds=15,
        max_calls=60,
        skill_max_iterations=4,
    )

    assert limits.rounds == 4
    assert limits.calls == 60
