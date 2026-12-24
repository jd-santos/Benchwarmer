from benchwarmer.topics import TOPIC_RULES, TOPIC_RULES_VERSION, suggest_topics


def test_rules_have_stable_unique_ids_and_nonempty_aliases() -> None:
    assert len({rule.id for rule in TOPIC_RULES}) == len(TOPIC_RULES)
    assert all(
        rule.aliases and all(alias.strip() for alias in rule.aliases)
        for rule in TOPIC_RULES
    )


def test_topics_use_literal_aliases_and_prefer_title_evidence() -> None:
    suggestions = suggest_topics(
        "ＥＬＤＥＮ-RING and WARHAMMER 40,000",
        [
            (
                "event-1",
                "block-1",
                "an NBA game, Shadow of the Erdtree, and Obsidian vaults",
            ),
            ("event-2", "block-2", "An Obsidian vault and another basketball game"),
        ],
    )
    by_id = {item.topic_id: item for item in suggestions}
    assert set(by_id) == {"elden-ring", "warhammer-40k", "basketball", "obsidian"}
    assert len(suggestions) == len(by_id)
    assert all(item.rules_version == TOPIC_RULES_VERSION for item in suggestions)
    assert by_id["elden-ring"].field == "title"
    assert by_id["elden-ring"].event_id is None
    assert by_id["basketball"].matched_alias == "NBA"
    assert by_id["basketball"].block_id == "block-1"
    assert by_id["obsidian"].event_id == "event-2"


def test_topics_do_not_match_word_fragments_or_span_blocks() -> None:
    assert not suggest_topics(
        "unbasketball and WH40Kish",
        [("event", "first", "Elden"), ("event", "second", "Ring")],
    )
