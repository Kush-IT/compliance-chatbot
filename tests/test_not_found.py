from app.not_found import not_found_reply


def test_points_to_the_official_source_for_the_topic():
    t = not_found_reply("What is the GST rate on ice cream?")
    assert t.startswith("I don't have a verified answer") and "cbic-gst.gov.in" in t and "mca.gov.in" not in t
    assert "epfindia.gov.in" in not_found_reply("EPF rule for interns?")


def test_a_state_outside_the_sources_is_named():
    t = not_found_reply("Professional tax due date in Karnataka")
    assert "Karnataka's are not in my sources" in t and "Karnataka Government's professional tax" in t
    assert "Karnataka's are not in my sources" in not_found_reply("professional tax in Bengaluru")
    assert "Karnataka rules are not in my sources" in not_found_reply("Karnataka GST registration rule")
    assert "not in my sources" not in not_found_reply("shop act rule in Mumbai")


def test_unknown_topic_still_gives_a_place_to_check():
    assert "ministry or department" in not_found_reply("How do I register a trademark?")


def test_state_set_topic_points_to_that_states_office():
    t = not_found_reply("what is minimum wage in gujarat")
    assert "Minimum wages rules are set by each State, and Gujarat's are not in my sources" in t
    assert "Gujarat Government's Labour Department" in t and "epfindia" not in t and "Tip:" not in t


def test_labour_pointer_follows_the_scheme_asked_about():
    assert "esic.gov.in" in not_found_reply("ESI rule for apprentices?")
    t = not_found_reply("Is gratuity payable to interns?")
    assert "labour.gov.in" in t and "epfindia" not in t


def test_minimum_wage_reply_offers_the_central_sphere_rates():
    assert "Central-sphere rates" in not_found_reply("what is minimum wage in gujarat")


def test_minimum_wage_clarify_offers_central_sphere():
    from app.regime import state_question
    q = state_question("minimum wage for watch and ward")
    assert q["options"][0]["label"] == "Central sphere"
    assert state_question("central minimum wage for construction") is None
    assert state_question("professional tax rate")["options"][0]["label"] == "Maharashtra"


def test_minimum_wage_asks_central_or_state_even_with_a_city():
    from app.regime import state_question, state_rates_missing
    q = state_question("minimum wage for sweeping in Pune")
    assert [o["label"] for o in q["options"]] == ["Central sphere", "Maharashtra State rates"]
    assert state_question("minimum wage for sweeping in Pune (Central sphere)") is None
    assert state_rates_missing("minimum wage for sweeping in Pune (Maharashtra State rates)")
    assert not state_rates_missing("minimum wage for sweeping in Pune (Central sphere)")


def test_gstr_forms_that_do_not_exist():
    from app.gst_forms import unknown_form_answer
    assert "no GST return called GSTR-12" in unknown_form_answer("What is GSTR-12?")
    assert unknown_form_answer("What is GSTR 13 due date") is not None
    for q in ("due date of GSTR-7", "GSTR-9C threshold", "what is gstr 2b", "GSTR-1 and GSTR-12"):
        assert unknown_form_answer(q) is None
