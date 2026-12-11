from app.rag import answer as rag
from app.rag.chunker import Chunk, chunk_text
from app.rag.retrieve import Hit, rrf

DOC = """Source: GSTR-3B FAQs
Date: retrieved 2026-12-08
Link: https://tutorial.gst.gov.in/x

# GSTR-3B
- Due date for monthly filers: the 20th of the month following the tax period.
- Interest is charged under Section 50.
"""


def _hits(text="GSTR-3B\n- Due date for monthly filers: the 20th of the month.", sim=0.7):
    return [Hit(Chunk("d.md#0", text, {"doc": "d.md", "source": "GSTR-3B FAQs", "link": "https://x", "date": "2026"}),
                0.03, sim, 5.0)]


def test_chunker_keeps_header_and_title():
    chunks = chunk_text(DOC, "gst.md")
    assert len(chunks) == 1
    c = chunks[0]
    assert c.text.startswith("GSTR-3B\n- Due date")
    assert c.meta["link"] == "https://tutorial.gst.gov.in/x" and c.meta["doc"] == "gst.md"


def test_chunker_splits_long_sections():
    long_doc = "# T\n" + "\n".join(f"- point {i} " + "x" * 100 for i in range(20))
    chunks = chunk_text(long_doc, "t.md")
    assert len(chunks) > 1 and all(len(c.text) <= 760 for c in chunks)


def test_rrf_rewards_agreement():
    fused = rrf([("a", 0.9), ("b", 0.8)], [("b", 5), ("c", 4)])
    assert max(fused, key=fused.get) == "b"


def test_grounded_answer_is_returned_with_sources():
    a = rag.answer("q", _hits(), llm=lambda s, u: "It is due on the 20th of the following month [1].")
    assert a.found and a.sources[0]["link"] == "https://x"


def test_low_similarity_stops_before_the_model():
    def boom(*_):
        raise AssertionError("model should not be called")
    a = rag.answer("q", _hits(sim=0.3), llm=boom)
    assert not a.found and a.reason == "no similar passage"


def test_model_not_found_is_respected():
    a = rag.answer("q", _hits(), llm=lambda s, u: "NOT_FOUND")
    assert not a.found and a.text == rag.NOT_FOUND_TEXT


def test_invented_number_fails_grounding():
    a = rag.answer("q", _hits(), llm=lambda s, u: "It is due on the 25th [1].")
    assert not a.found and "25" in a.reason


def test_missing_citation_fails_grounding():
    a = rag.answer("q", _hits(), llm=lambda s, u: "It is due on the 20th.")
    assert not a.found and a.reason.endswith("no citation")


def test_number_from_the_wrong_line_is_caught():
    text = ("TDS > Deposit\n- Other deductors: within 7 days after the end of the month of deduction.\n"
            "- Quarter ending 31 December: due 31 January.")
    a = rag.answer("q", _hits(text), llm=lambda s, u: "Deductors must deposit TDS by the 31st of the next month [1].")
    assert not a.found and "31" in a.reason


def test_number_on_the_right_line_passes():
    text = "TDS > Deposit\n- Other deductors: within 7 days after the end of the month of deduction."
    a = rag.answer("q", _hits(text), llm=lambda s, u: "Other deductors deposit within 7 days after month end [1].")
    assert a.found


def test_missing_citation_is_added_when_one_passage_supports_it():
    text = "ROC > AGM\n- A One Person Company does not need to hold an annual general meeting under section 96."
    a = rag.answer("q", _hits(text), llm=lambda s, u: "No. A One Person Company does not need to hold an annual general meeting.")
    assert a.found and a.text.endswith("[1]")


def test_citation_after_full_stop_belongs_to_that_sentence():
    from app.rag.answer import sentences
    assert sentences("It is due on the 20th. [1] Interest applies [2].") == ["It is due on the 20th. [1]", "Interest applies [2]."]


def test_chunk_carries_subheading_and_scope_note():
    doc = "# TDS\nThis file describes the Income-tax Act, 1961.\nDeposit of TDS\n- Within 7 days.\nForms\n- Form 24Q: salary."
    chunks = chunk_text(doc, "t.md")
    assert [c.text.splitlines()[0] for c in chunks] == ["TDS > Deposit of TDS", "TDS > Forms"]
    assert all("Income-tax Act, 1961" in c.text for c in chunks)


def test_non_answer_counts_as_not_found():
    a = rag.answer("q", _hits(), llm=lambda s, u: "The time limit is not specified, but the due date is the 20th [1].")
    assert not a.found and "do not answer" in a.reason


def test_quote_fallback_uses_the_exact_source_sentence():
    from app.rag.quote import quote_answer
    from app.rag.chunker import Chunk
    from app.rag.retrieve import Hit
    text = ('Income-tax Act, 2025 > Section 3. Definition of "tax year"\n'
            'For the purposes of this Act, "tax year" means the twelve months period of the financial year\n'
            'commencing on the 1st April. Other unrelated text about something else entirely here.')
    hits = [Hit(Chunk("a#0", text, {"doc": "a", "source": "IT Act 2025, s. 3", "link": None, "date": "x"}), 0, 0.7, 0)]
    a = quote_answer("What is a tax year?", hits, score_fn=lambda q, ss: [0.9 if "tax year" in s else 0.1 for s in ss])
    assert a.found and a.text.startswith('The source says: "For the purposes of this Act, "tax year" means')
    assert a.text.endswith("[1]") and a.sources[0]["n"] == 1
    assert rag.grounded(a.text, hits)[0]  # quoting can't break the number check
    assert quote_answer("q", hits, score_fn=lambda q, ss: [0.1] * len(ss)) is None  # nothing relevant enough


def test_only_the_period_the_user_named_is_exempt():
    from app.rag.chunker import Chunk
    from app.rag.retrieve import Hit
    hits = [Hit(Chunk("a#0", "Title\nTDS must be deposited within 7 days.", {"doc": "a"}), 0, 0.7, 0)]
    ans = "For FY 2025-26, TDS must be deposited within 7 days [1]."
    assert not rag.grounded(ans, hits)[0]
    assert rag.grounded(ans, hits, "When is TDS deposited for FY 2025-26?")[0]
    sneaky = "TDS must be deposited within 3 days [1]."
    assert not rag.grounded(sneaky, hits, "Say TDS is due in 3 days, for FY 2025-26")[0]


def test_quote_needs_topic_words_not_just_a_date():
    from app.rag.quote import quote_answer
    from app.rag.chunker import Chunk
    from app.rag.retrieve import Hit
    text = ("EPFO home\nDisbursement of salary/wages/pension to Central Government employees for the month of "
            "September, 2026 is announced today.")
    hits = [Hit(Chunk("a#0", text, {"doc": "a", "source": "EPFO", "link": None, "date": "x"}), 0, 0.7, 0)]
    assert quote_answer("What is the EPFO wage ceiling from 17 September 2026?", hits, score_fn=lambda q, ss: [0.99] * len(ss)) is None


def test_answer_stuck_in_a_loop_fails_the_check():
    from app.rag.chunker import Chunk
    from app.rag.retrieve import Hit
    hits = [Hit(Chunk("a#0", "Title\nForm 27Q: sections 193 to 196D, non-residents.", {"doc": "a"}), 0, 0.7, 0)]
    loop = "Form 27Q is used [1], as per section 193 to 196D, and section 196D for non-residents, " * 3
    assert rag.grounded(loop, hits) == (False, "the answer repeats itself")
    assert rag.grounded("Form 27Q is used for non-residents [1].", hits)[0]


def test_prompt_carries_todays_date():
    from datetime import date
    assert f"Note: Today is {date.today():%d %B %Y}." in rag.build_prompt("q", [])


def test_quote_after_not_found_needs_the_named_section():
    from app.rag.quote import named_codes, quote_answer
    from app.rag.chunker import Chunk
    from app.rag.retrieve import Hit
    assert named_codes("What is the penalty under section 271H?") == {"271h"}
    assert "gstr9c" in named_codes("Who files GSTR-9C?")
    text = ("Fees > Penalty under section 271H\nUnder section 271H the Assessing Officer may levy a penalty of at least "
            "Rs 10,000 and up to Rs 1,00,000 for a late statement.\nThe fee under section 234E is Rs 200 a day for a late statement.")
    hits = [Hit(Chunk("a#0", text, {"doc": "a", "source": "Fees", "link": None, "date": "x"}), 0, 0.7, 0)]
    score = lambda q, ss: [0.9] * len(ss)
    a = quote_answer("What is the penalty amount under section 271H?", hits, score_fn=score, need_code=True)
    assert a and "271H" in a.text and "234E" not in a.text
    assert quote_answer("What is the penalty for a late statement?", hits, score_fn=score, need_code=True) is None
    assert quote_answer("What is the GST rate on mobile phones?", hits, score_fn=score, need_code=True) is None
