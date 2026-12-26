"""Directory and prefix filters for the idea search."""

import pytest
import search_add_ideas as search
from shared.suite import call_main, write_under


def test_directory_filters_keep_lines_and_close_timed_blocks(tmp_path):
    path = write_under(
        tmp_path,
        "events/test.txt",
        "add_ideas = AAA_first\nadd_timed_idea = {\n\tidea = BBB_next\n}\nidea = stray\n",
    )
    write_under(tmp_path, "no_match.txt", "other = yes\n")
    other = write_under(tmp_path, "test.other", "add_ideas = CCC_last\n")
    matches = [
        ("AAA_first", 1, "add_ideas = AAA_first", "add_ideas"),
        ("BBB_next", 3, "idea = BBB_next", "add_timed_idea"),
    ]
    assert search.search_directory(str(tmp_path)) == {str(path): matches}
    assert search.search_directory(str(tmp_path), []) == {}
    assert search.search_directory(str(tmp_path), [".other"]) == {
        str(other): [("CCC_last", 1, "add_ideas = CCC_last", "add_ideas")]
    }
    assert search.filter_excluded_tags(matches, []) == matches
    assert search.filter_excluded_tags(matches, ["CCC", "AAA"]) == matches[1:]


# Case: command flags, output after filtering the directory.
_CLI_CASES = {
    "deduplicate and sort": (
        ["--unique-tags"],
        "Found 3 unique idea tags:\n  AAA\n  BBB\n  BBB_timed\n",
    ),
    "braced tag and plain tag": (
        ["--pattern-type", "add_ideas", "--unique-tags"],
        "Found 2 unique idea tags:\n  AAA\n  BBB\n",
    ),
    "timed tags only": (
        ["--pattern-type", "add_timed_idea", "--unique-tags"],
        "Found 2 unique idea tags:\n  BBB\n  BBB_timed\n",
    ),
    "filter both ways": (
        ["--pattern-type", "add_ideas", "--exclude", "BBB", "--unique-tags"],
        "Found 1 unique idea tags:\n  AAA\n",
    ),
    "no matches left": (
        ["--pattern-type", "add_timed_idea", "--exclude", "BBB"],
        "No idea patterns found.\n",
    ),
}


@pytest.mark.parametrize("flags, expected", _CLI_CASES.values(), ids=_CLI_CASES)
def test_directory_cli_filters(tmp_path, monkeypatch, capsys, flags, expected):
    write_under(tmp_path, "a.txt", "add_ideas = { BBB }\nadd_ideas = AAA\n")
    write_under(
        tmp_path,
        "b.yml",
        "add_timed_idea = {\n\tidea = BBB\n}\nadd_timed_idea = {\n\tidea = BBB_timed\n}\n",
    )
    call_main(monkeypatch, search, "-d", tmp_path, *flags)
    assert capsys.readouterr().out == expected


# Case: command flags, detail following the tag.
_DETAILS = {
    "full": ([], " (line 2): add_ideas = AAA"),
    "no numbers": (["--no-line-numbers"], ": add_ideas = AAA"),
    "no source": (["--no-full-line"], " (line 2)"),
}


@pytest.mark.parametrize("flags, detail", _DETAILS.values(), ids=_DETAILS)
def test_file_cli_reports_original_line(tmp_path, monkeypatch, capsys, flags, detail):
    source = write_under(tmp_path, "a.txt", "# comment\n  add_ideas = AAA\n")
    empty = write_under(tmp_path, "b.txt", "add_ideas = AAA BBB\n")
    call_main(monkeypatch, search, source, empty, *flags)
    output = capsys.readouterr().out
    assert f"Found 1 idea patterns in 1 files:\n\nFile: {source}\n" in output
    assert output.endswith(f"  AAA (add_ideas){detail}\n\n")


# Case: command flags, expected path type.
_MISSING = {"file": ([], "file"), "directory": (["-d"], "directory")}


@pytest.mark.parametrize("flags, kind", _MISSING.values(), ids=_MISSING)
def test_missing_path_is_reported(tmp_path, monkeypatch, capsys, flags, kind):
    missing = tmp_path / "missing"
    call_main(monkeypatch, search, *flags, missing)
    assert capsys.readouterr().out == (
        f"Warning: {missing} is not a {kind}, skipping...\nNo idea patterns found.\n"
    )


def test_read_failure_names_the_file(tmp_path, capsys):
    missing = str(tmp_path / "missing.txt")
    assert search.search_file(missing) == []
    assert f"Error reading file {missing}:" in capsys.readouterr().out
