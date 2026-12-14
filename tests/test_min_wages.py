from app.min_wages import answer, gujarat_answer
from app.regime import state_question, state_rates_missing


def test_central_rates_use_the_citys_area():
    a = answer("minimum wage for unskilled agriculture worker in Surat (Central sphere)")
    assert "Area B (Surat)" in a and "Rs 491" in a and "Rs 537" not in a
    assert "Rs 840" in answer("minimum wage for sweeping in Pune (Central sphere)")
    assert "Rs 1,111" in answer("central minimum wage for watch and ward with arms in Delhi")
    m = answer("central minimum wage for highly skilled mine worker")
    assert "Rs 979" in m and "Rs 1,095" in m


def test_central_table_only_when_central_and_an_employment_are_named():
    assert answer("minimum wage for sweeping in Pune") is None          # Central or State not said yet
    assert answer("how is the central VDA worked out?") is None         # no employment: left to the documents


def test_gujarat_state_rates():
    a = gujarat_answer("minimum wage for unskilled contract worker in Surat (Gujarat State rates)")
    assert "Rs 524.50" in a and "Rs 72.50" in a and "Rs 158.50" in a
    assert "not in my sources" in a  # the scheduled employments' basic rates
    assert gujarat_answer("minimum wage in Pune (Maharashtra State rates)") is None
    assert gujarat_answer("minimum wage in Ahmedabad (Central sphere)") is None


def test_state_rate_choice():
    assert [o["label"] for o in state_question("minimum wage in gujarat")["options"]] == ["Central sphere", "Gujarat State rates"]
    assert not state_rates_missing("minimum wage in gujarat (Gujarat State rates)")
    assert state_rates_missing("minimum wage in Pune (Maharashtra State rates)")
