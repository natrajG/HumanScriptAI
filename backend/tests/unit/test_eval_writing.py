from evals.run_evals import suite_writing


async def test_quality_engine_ranks_better_text_higher_on_every_eval_pair():
    result = await suite_writing()
    failures = [r for r in result["rows"] if not r["pass"]]
    assert not failures, failures
