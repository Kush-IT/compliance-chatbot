from app.not_found import not_found_reply


def test_points_to_the_official_source_for_the_topic():
    t = not_found_reply("What is the GST rate on ice cream?")
    assert t.startswith("I don't have a verified answer") and "cbic-gst.gov.in" in t and "mca.gov.in" not in t
    assert "epfindia.gov.in" in not_found_reply("EPF rule for interns?")


def test_a_state_outside_the_sources_is_named():
    t = not_found_reply("Professional tax due date in Karnataka")
    assert "Karnataka rules are not in my sources" in t
    assert "Karnataka rules" in not_found_reply("professional tax in Bengaluru")
    assert "not in my sources" not in not_found_reply("shop act rule in Mumbai")


def test_unknown_topic_still_gives_a_place_to_check():
    assert "ministry or department" in not_found_reply("How do I register a trademark?")
