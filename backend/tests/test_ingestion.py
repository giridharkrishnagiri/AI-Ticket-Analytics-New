from pathlib import Path

from app.services.ingestion import (
    build_raw_data,
    find_likely_created_date,
    find_likely_ticket_id,
    hash_raw_row,
    iter_ticket_file_rows,
    make_unique_headers,
)


def test_make_unique_headers_dedupes_and_fills_blanks() -> None:
    headers = make_unique_headers(["number", "number", None, "State"])
    assert headers == ["number", "number__2", "column_3", "State"]


def test_build_raw_data_maps_and_captures_extra_values() -> None:
    raw = build_raw_data(["a", "b"], ["1", "2", "3"])
    assert raw == {"a": "1", "b": "2", "__extra_1": "3"}


def test_find_likely_ticket_id_matches_normalized_columns() -> None:
    assert find_likely_ticket_id({"Number": "INC001"}) == "INC001"
    assert find_likely_ticket_id({"Sys ID": "abc"}) == "abc"
    assert find_likely_ticket_id({"unrelated": "x"}) is None


def test_find_likely_created_date_matches_normalized_columns() -> None:
    assert find_likely_created_date({"sys_created_on": "2026-06-01"}) == "2026-06-01"
    assert find_likely_created_date({"Opened": "2026-06-02"}) == "2026-06-02"
    assert find_likely_created_date({"nothing": "x"}) is None


def test_hash_raw_row_is_order_independent() -> None:
    assert hash_raw_row({"a": "1", "b": "2"}) == hash_raw_row({"b": "2", "a": "1"})
    assert hash_raw_row({"a": "1"}) != hash_raw_row({"a": "2"})


def test_iter_csv_rows_skips_header_and_blank_rows(tmp_path: Path) -> None:
    csv_path = tmp_path / "incidents.csv"
    csv_path.write_text(
        "number,short_description,state\n"
        "INC001,Login issue,Resolved\n"
        ",,\n"
        "INC002,VPN down,Open\n",
        encoding="utf-8",
    )
    rows = list(iter_ticket_file_rows(csv_path))
    assert [row.row_number for row in rows] == [2, 4]
    assert rows[0].raw_data["number"] == "INC001"
    assert rows[1].raw_data["state"] == "Open"
