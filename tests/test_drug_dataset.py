import sqlite3

from app.drugs import dataset_builder, lookup


def write_kaggle_style(raw):
    raw.mkdir(parents=True)
    (raw / "drug_interaction.csv").write_text(
        "index,mechanism,action,drugA,drugB\n"
        "1,The risk of bleeding can be increased,increase,Warfarin,Aspirin\n"
        "2,The risk of bleeding can be increased,increase,Aspirin,Warfarin\n"   # same pair reversed: deduped
        "3,other,effect,Losartan,Losartan\n")                                  # self pair: dropped
    (raw / "drug_information_1258.csv").write_text(
        "id,name,target,enzyme,smile\nDB1,Warfarin,a,b,c\nDB2,Aspirin,,,\nDB3,Losartan,,,\n")


def test_builder_dedupes_and_drops_self_pairs(tmp_path):
    write_kaggle_style(tmp_path / "raw")
    stats = dataset_builder.build_database(tmp_path / "raw", tmp_path / "out" / "d.db")
    assert stats == {"drugs": 3, "interactions": 1, "self_pairs_removed": 1}
    row = sqlite3.connect(tmp_path / "out" / "d.db").execute("SELECT drug_a, drug_b FROM interactions").fetchone()
    assert row == ("Aspirin", "Warfarin")


def test_builder_accepts_other_column_names_and_derives_drug_list(tmp_path):
    raw = tmp_path / "raw"
    raw.mkdir()
    (raw / "ddi.csv").write_text("Drug 1,Drug 2,Interaction Description\nIbuprofen,Lisinopril,May reduce effect\n")
    stats = dataset_builder.build_database(raw, tmp_path / "d.db")
    assert stats["interactions"] == 1 and stats["drugs"] == 2


def test_builder_without_interaction_csv_fails_clearly(tmp_path):
    (tmp_path / "raw").mkdir()
    (tmp_path / "raw" / "x.csv").write_text("foo,bar\n1,2\n")
    try:
        dataset_builder.build_database(tmp_path / "raw", tmp_path / "d.db")
    except FileNotFoundError as exc:
        assert "No interaction CSV" in str(exc)
    else:
        raise AssertionError("expected FileNotFoundError")


def test_lookup_builds_database_automatically_from_raw_csvs(tmp_path, monkeypatch):
    base = tmp_path / "drug_interactions"
    write_kaggle_style(base / "raw")
    monkeypatch.setattr(lookup, "DATABASE_FILE", base / "processed" / "drug_interactions.db")
    monkeypatch.setattr(lookup, "_BUILD_TRIED", False)
    lookup._load_database_drugs.cache_clear()
    records = lookup.find_interactions("Warfarin", "Aspirin")
    assert any(r["source_name"].startswith("Kaggle") for r in records)
    assert (base / "processed" / "drug_interactions.db").exists()
    lookup._load_database_drugs.cache_clear()
