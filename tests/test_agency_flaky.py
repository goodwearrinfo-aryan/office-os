import pytest
from office_os.agency.flaky import Flaky


def test_flaky_adds_record() -> None:
    f = Flaky()
    f.add("test1", "commit1", True)
    assert f.record == [{"test": "test1", "commit": "commit1", "passed": True}]


def test_flaky_flaky_list_empty() -> None:
    f = Flaky()
    assert f.flaky() == []


def test_flaky_flaky_list_one_record() -> None:
    f = Flaky()
    f.add("test1", "commit1", True)
    assert f.flaky() == []


def test_flaky_same_test_same_commit_pass_and_fail() -> None:
    f = Flaky()
    f.add("test1", "commit1", True).add("test1", "commit1", False)
    result = f.flaky()
    assert result == [("test1", 2, 1)]


def test_flaky_different_tests_same_commit() -> None:
    f = Flaky()
    f.add("test1", "commit1", True).add("test2", "commit1", False)
    assert f.flaky() == []


def test_flaky_same_test_different_commits() -> None:
    f = Flaky()
    f.add("test1", "commit1", True).add("test1", "commit2", False)
    assert f.flaky() == []


def test_flaky_multiple_commits_some_flaky_sorted_worst_first() -> None:
    f = Flaky()
    # test1 on commit1: 2 pass, 1 fail -> total 3, fail 1
    f.add("test1", "commit1", True)
    f.add("test1", "commit1", True)
    f.add("test1", "commit1", False)
    # test1 on commit2: 1 pass, 2 fail -> total 3, fail 2
    f.add("test1", "commit2", True)
    f.add("test1", "commit2", False)
    f.add("test1", "commit2", False)
    # test2 on commit1: 1 pass, 1 fail -> total 2, fail 1
    f.add("test2", "commit1", True)
    f.add("test2", "commit1", False)
    # test3 on commit1: 2 pass -> not flaky
    f.add("test3", "commit1", True)
    f.add("test3", "commit1", True)

    result = f.flaky()
    # Sorted by fail_count desc: test1/commit2 (2), test1/commit1 (1), test2/commit1 (1)
    assert result[0] == ("test1", 3, 2)
    assert result[1] == ("test1", 3, 1)
    assert result[2] == ("test2", 2, 1)
    assert len(result) == 3


def test_flaky_chaining_returns_self() -> None:
    f = Flaky()
    returned = f.add("test1", "commit1", True)
    assert returned is f


def test_flaky_multiple_adds_accumulate() -> None:
    f = Flaky()
    f.add("test1", "commit1", True)
    f.add("test1", "commit1", False)
    f.add("test1", "commit1", False)
    # total 3, fail 2
    assert f.flaky() == [("test1", 3, 2)]
