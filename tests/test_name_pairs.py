import csv
import random

from lxml import etree

from trade_defence_desk.name_pairs import (
    Names,
    build_pairs,
    clean_key,
    is_name,
    names_in_act,
    sister_company,
    spelling_variant,
    split_cell,
    tidy,
    write,
)


def test_clean_key_matches_example_04():
    assert clean_key("Hubei Unibon Non-Woven Co., Ltd.") == "hubei unibon non-woven"
    assert clean_key("Shouguang Fada Cloth Company Limited") == clean_key(
        "Shouguang Fada Cloth Co., Ltd."
    )


def test_split_cell_reads_a_grouped_cell():
    cell = "Meihua Group: • Jilin Meihua Amino Acid Co., Ltd • Eppen Asia Pte. Ltd."
    assert split_cell(cell) == ["Jilin Meihua Amino Acid Co., Ltd", "Eppen Asia Pte. Ltd."]


def test_fallback_rows_and_numbers_are_not_names():
    assert not is_name("All other companies")
    assert not is_name("Other cooperating companies listed in Annex I")
    assert not is_name("40,8 %")
    assert not is_name("Birla Cable Ltd and Universal Cables Ltd")
    assert is_name("Egyptian Petrochemicals Company")


def test_tidy_drops_short_name_definitions():
    assert tidy("Tienshan (Handan) Tableware Co., Ltd. (“Tienshan”)") == (
        "Tienshan (Handan) Tableware Co., Ltd."
    )


def test_names_in_act_reads_the_company_column():
    x = "http://www.w3.org/1999/xhtml"
    root = etree.fromstring(
        f'<html xmlns="{x}"><body><table><tbody>'
        "<tr><td>Company</td><td>Duty</td><td>TARIC additional code</td></tr>"
        "<tr><td>Hubei Unibon Non-Woven Co., Ltd.</td><td>39,8 %</td><td>89AB</td></tr>"
        "<tr><td>All other companies</td><td>48,1 %</td><td>8999</td></tr>"
        "</tbody></table></body></html>"
    )
    assert names_in_act(root) == [["Hubei Unibon Non-Woven Co., Ltd."]]


def test_spelling_variant_keeps_the_entity():
    rng = random.Random(1)
    name = "Hebei Saikefu Nonwoven Co., Ltd."
    for _ in range(20):
        variant = spelling_variant(name, rng)
        assert variant is not None and variant != name
        assert "saikefu" in variant.lower()


def test_sister_company_keeps_place_and_brand():
    rng = random.Random(1)
    sister = sister_company("Hubei Unibon Non-Woven Co., Ltd.", rng)
    assert sister is not None and sister.startswith("Hubei Unibon ")
    assert clean_key(sister) != clean_key("Hubei Unibon Non-Woven Co., Ltd.")


def sample_names() -> Names:
    names = Names()
    for i in range(40):
        names.acts[f"Place{i % 5} Brand{i} Ceramic Co., Ltd."].add(f"3A{i:02d}")
    names.acts["Place0 Brand0 Ceramic Co.,Ltd."].add("3B00")
    names.groups.append(["Place1 Brand1 Ceramic Co., Ltd.", "Place2 Brand2 Ceramic Co., Ltd."])
    return names


def test_build_pairs_is_fixed_by_the_seed_and_has_no_repeats():
    a, b = build_pairs(sample_names()), build_pairs(sample_names())
    assert a == b
    keys = [frozenset((p.name_a, p.name_b)) for p in a]
    assert len(keys) == len(set(keys))
    assert all(p.name_a != p.name_b for p in a)
    assert {p.kind for p in a} >= {"spelling_real", "spelling_made", "same_group", "unrelated"}


def test_write_keeps_the_kind_out_of_the_pairs_file(tmp_path):
    write(build_pairs(sample_names()), tmp_path)
    with (tmp_path / "pairs.csv").open(encoding="utf-8") as fh:
        header = next(csv.reader(fh))
    assert header == ["pair_id", "name_a", "name_b"]
    with (tmp_path / "build.csv").open(encoding="utf-8") as fh:
        assert next(csv.reader(fh)) == ["pair_id", "kind", "source_acts"]
