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
