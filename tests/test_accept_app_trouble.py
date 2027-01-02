"""Acceptance test, written before the module. It is skipped until office_os/app_trouble.py exists."""
import pytest

trouble = pytest.importorskip("office_os.app_trouble")


@pytest.mark.parametrize("raw, words", [
    ("[Errno 11] Resource temporarily unavailable", "The server was full, so this try stopped."),
    ("RuntimeError: can't start new thread", "The server was full, so this try stopped."),
    ("[Errno 12] Cannot allocate memory", "The server was full, so this try stopped."),
    ("OSError: [Errno 28] No space left on device", "The server's disk was full, so this try stopped."),
    ("TimeoutError: the read operation timed out", "It took too long, so this try stopped."),
    ("<urlopen error [Errno -2] Name or service not known>", "The connection dropped, so this try stopped."),
    ("ConnectionResetError: [Errno 104] Connection reset by peer", "The connection dropped, so this try stopped."),
    ("KeyError: 'asks'", "Something broke on the server, so this try stopped."),
    ("Traceback (most recent call last): File x", "Something broke on the server, so this try stopped."),
    ("[Errno 2] No such file or directory: '/tmp/x'", "Something broke on the server, so this try stopped."),
])
def test_machine_words_become_plain_words(raw, words):
    assert trouble.plain(raw) == words


@pytest.mark.parametrize("text", ["The code didn't pass its tests yet.", "Fixed the error page", "Error pages now have a title", ""])
def test_plain_words_stay(text):
    assert trouble.plain(text) == text


def test_none_is_empty():
    assert trouble.plain(None) == "" and trouble.area(None) == ("", "")


def test_the_area_comes_off_a_title():
    assert trouble.area("Office app: today's score, each team's goal") == ("Office app", "Today's score, each team's goal")
    assert trouble.area("Add-ons: the list finds them: all") == ("Add-ons", "The list finds them: all")
    assert trouble.area("A one-page offer sheet for agencies") == ("", "A one-page offer sheet for agencies")
    assert trouble.area("Review PR #65 (part 2 of 3): build jobs") == ("", "Review PR #65 (part 2 of 3): build jobs"), "a digit or a # is no area"
    assert trouble.area("This is a very long sentence before it: then more") == ("", "This is a very long sentence before it: then more"), "an area has at most 24 letters"
    assert trouble.area("Office app: ") == ("", "Office app:")
