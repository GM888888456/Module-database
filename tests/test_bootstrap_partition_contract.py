from pathlib import Path

ROOT = Path(__file__).parents[1]


def test_confirmed_life_history_memories_are_bootstrapped_into_immutable_foundation():
    source = (ROOT / "src/amo_data/bootstrap_life_history.py").read_text(encoding="utf-8")
    start = source.index("async def _get_or_create_memory")
    end = source.index("async def bootstrap_life_history", start)
    memory_writer = source[start:end]
    assert 'partition: str = PARTITION' in memory_writer
    assert 'visibility: str = VISIBILITY' in memory_writer
    assert '"IMMUTABLE" if partition == "FOUNDATION" else "APPEND_ONLY"' in memory_writer
    assert 'partition=partition' in memory_writer
    assert 'visibility=visibility' in memory_writer
    assert 'mutability=mutability' in memory_writer


def test_unconfirmed_wedding_ritual_details_remain_growth_candidates():
    source = (ROOT / "src/amo_data/bootstrap_life_history.py").read_text(encoding="utf-8")
    proposed = source[source.index('memory_key="shen-xinmo:wedding:ceremony-framework"'):]
    proposed = proposed[:proposed.index('product = seed["organization_and_product"]')]
    assert 'verification="PROPOSED"' in proposed
    assert 'partition="GROWTH"' in proposed
    assert 'visibility="PRIVATE"' in proposed
