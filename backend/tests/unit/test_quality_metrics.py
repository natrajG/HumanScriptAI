from app.services.quality.metrics import analyze_text, learn_voice, word_count

GOOD = (
    "Retrieval-augmented generation (RAG) couples a language model with an external document index [1]. "
    "This design reduces unsupported statements, although it introduces new failure modes. "
    "In particular, a model may cite a passage that does not entail the generated claim.\n\n"
    "However, existing evaluations rarely measure whether citations actually support the text [2]. "
    "We therefore propose a passage-level entailment check that operates on each cited sentence. "
    "The check is lightweight, and it can be applied to any retriever."
)

REPETITIVE = ("The model is very good. The model is very fast. The model is very accurate. "
              "The model is very robust. The model is very simple. The model is very novel. "
              "It is important to note that the model is the best in order to show results.")


def test_scores_are_bounded_and_have_criteria():
    rep = analyze_text(GOOD).dict()
    assert rep["criteria"] and rep["scores"]
    for v in rep["scores"].values():
        if v is not None:
            assert 0 <= v <= 100


def test_repetition_and_openings_penalised():
    good = analyze_text(GOOD).scores
    bad = analyze_text(REPETITIVE)
    assert bad.scores["sentence_openings"] < good["sentence_openings"]
    cats = {i.category for i in bad.issues}
    assert cats, "repetitive text should produce actionable issues"


def test_unsupported_claim_flagged():
    rep = analyze_text(GOOD + "\n\nOur method significantly outperforms all prior approaches by 35%.")
    assert any("evidence" in i.category or "claim" in i.category for i in rep.issues)


def test_voice_learning_and_word_count():
    v = learn_voice([GOOD, GOOD])
    assert v and isinstance(v, dict)
    assert word_count("one two three") == 3
