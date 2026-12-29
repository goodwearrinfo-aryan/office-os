"""Office client reports: weekly status, case studies, branded HTML.

Money is paise as int. Nothing here sends, pays, deletes or merges.
"""

import html

__all__ = ["weekly", "case_study", "brand"]


def _rupees(paise):
    """Format paise as a plain rupee string, e.g. Rs 1,250.00."""
    sign = "-" if paise < 0 else ""
    paise = abs(int(paise))
    rupees, rest = divmod(paise, 100)
    return "{}Rs {:,.2f}".format(sign, rupees + rest / 100)


def _split(jobs):
    """Sort jobs into (done, doing, waiting); unknown status waits."""
    done, doing, waiting = [], [], []
    for job in jobs:
        status = job.get("status", "waiting")
        if status == "done":
            done.append(job)
        elif status == "doing":
            doing.append(job)
        else:
            waiting.append(job)
    return done, doing, waiting


def _titles(jobs):
    """Join job titles in plain words; 'nothing' when empty."""
    if not jobs:
        return "nothing"
    return ", ".join(job.get("title", "Untitled") for job in jobs)


def weekly(client, jobs):
    """A short plain-words weekly summary for one client."""
    done, doing, waiting = _split(jobs)
    lines = [
        "Weekly update for {} from Office.".format(client),
        "Finished: {}.".format(_titles(done)),
        "In progress: {}.".format(_titles(doing)),
        "Waiting: {}.".format(_titles(waiting)),
    ]
    return "\n".join(lines)


def case_study(client, jobs, writer=None):
    """A short before-and-after from finished jobs only; invents nothing.

    Returns the text; if `writer` is given, it is called with the text.
    """
    done, _, _ = _split(jobs)
    if not done:
        text = "Nothing finished yet for {}, so no case study.".format(client)
    else:
        lines = ["Case study for {} from Office.".format(client)]
        for job in done:
            lines.append("{}: before {}, after {} ({}).".format(
                job.get("title", "Untitled"),
                job.get("before", "not recorded"),
                job.get("after", "not recorded"),
                _rupees(job.get("amount_paise", 0)),
            ))
        text = "\n".join(lines)
    if writer is not None:
        writer(text)
    return text


def brand(text, name, colour):
    """Wrap text in simple HTML carrying the client's name and colour."""
    safe_text = html.escape(text)
    safe_name = html.escape(name)
    return (
        "<!DOCTYPE html>\n"
        '<html lang="en">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        "<title>{name} — Office</title>\n"
        "<style>body {{ color: {colour}; font-family: sans-serif; }}</style>\n"
        "</head>\n"
        "<body>\n"
        "<h1>{name}</h1>\n"
        "<p>{text}</p>\n"
        "<p><small>Sent by Office.</small></p>\n"
        "</body>\n"
        "</html>\n"
    ).format(name=safe_name, colour=html.escape(colour), text=safe_text)
