"""Room to work: nothing a test run starts is left behind, and Office acts before the server is full."""
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from office_os.agency import builder, health

LINUX = os.path.exists("/proc/self")


def _alive_or_zombie(pid: int) -> str:
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        return "gone"
    return "zombie" if stat[stat.rindex(")") + 2:].split()[0] == "Z" else "running"


# A test that starts a program in a session of its own and doesn't wait for it, as a server does.
LEAKY = ("import subprocess, sys, pathlib; p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'], "
         "start_new_session=True); pathlib.Path(sys.argv[1]).write_text(str(p.pid)){tail}")


@pytest.mark.skipif(not LINUX, reason="the subreaper is Linux only")
def test_a_program_a_test_left_in_its_own_session_is_closed_when_the_run_ends(tmp_path):
    f = tmp_path / "pid"
    out = builder._sub([sys.executable, "-c", LEAKY.format(tail=""), str(f)], str(tmp_path), dict(os.environ), 30)
    assert out.returncode == 0
    pid = int(f.read_text())
    time.sleep(0.2)
    assert _alive_or_zombie(pid) == "gone"


@pytest.mark.skipif(not LINUX, reason="the subreaper is Linux only")
def test_a_run_that_runs_out_of_time_leaves_nothing_behind_either(tmp_path):
    f = tmp_path / "pid"
    with pytest.raises(subprocess.TimeoutExpired):
        builder._sub([sys.executable, "-c", LEAKY.format(tail="; import time; time.sleep(60)"), str(f)],
                     str(tmp_path), dict(os.environ), 2)
    pid = int(f.read_text())
    time.sleep(0.2)
    assert _alive_or_zombie(pid) == "gone"
    assert not health._STARTED  # the group it started is no longer on the list of leftovers


def test_test_runs_start_fewer_node_threads(tmp_path, monkeypatch):
    seen = {}
    monkeypatch.setattr(builder, "_sub", lambda cmd, cwd, env, limit: seen.update(env) or
                        subprocess.CompletedProcess(cmd, 0, stdout="1 passed", stderr=""))
    assert builder.run_tests(tmp_path)[0]
    assert seen["UV_THREADPOOL_SIZE"] == "2" and seen["NODE_OPTIONS"] == "--v8-pool-size=2"


def test_a_build_that_couldnt_start_a_program_goes_back_without_using_a_try(office):
    import io
    import tarfile
    from office_os.agency import orchestra
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, data in (("r-1/office_os/__init__.py", b""), ("r-1/office_os/agency/__init__.py", b"")):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    orchestra.add(office, "build", "Board", {"goal": "add a board", "write": ["office_os/agency/board.py"],
                                             "branch": "b"}, ref="build:b:v1")
    j = orchestra.claim(office, "w1", lanes=("hard",))

    class Brain:
        models = {"hard": "h", "fast": "f"}

        def chat(self, messages, **kw):
            return "=== FILE: office_os/agency/board.py ===\ndef post():\n    return 1\n=== END FILE ==="

    def run(cmd, cwd, env, **kw):
        return subprocess.CompletedProcess(cmd, 1, stdout="E   BlockingIOError: [Errno 11] Resource temporarily "
                                                          "unavailable\n1 failed", stderr="")
    done = builder.run_build(office, Brain(), j, "w1", env={"OFFICE_BUILD_PLAN": "off"},
                             get=lambda url: buf.getvalue(), run=run)
    assert done["status"] == "queued" and done["tries"] == 0
    assert health.load(office)["eagain_in_a_row"] == 1


def _read(share_tasks):
    return lambda: {"tasks": share_tasks, "task_cap": 100, "zombies": 0, "memory": None, "memory_cap": None}


def test_a_tight_server_closes_office_s_leftovers_and_takes_fewer_jobs(office):
    killed = []
    health._STARTED.clear()
    health.started(4242)
    out = health.tick(office, {}, read=_read(85), kill=lambda pg, sig: killed.append(pg), now=time.time() + 60)
    assert killed == [4242] and out["did"] and health.fewer(office)
    assert "closed 1 leftover test run" in health.line(office)
    health.tick(office, {}, read=_read(10), now=time.time() + 10 ** 4)
    assert not health.fewer(office, now=time.time() + 10 ** 4)


def test_a_full_server_saves_and_restarts_once_then_waits_hours(office):
    saved, restarts = [], []
    now = 1_000_000.0
    for i in range(3):
        health.tick(office, {}, read=_read(97), save=lambda: saved.append(1),
                    restart=lambda: restarts.append(1) or True, kill=lambda *a: None, now=now + i, up_since=0)
    assert saved == [1] and restarts == [1] and "restarted itself" in health.line(office)
    for i in range(6):
        health.tick(office, {}, read=_read(97), restart=lambda: restarts.append(1) or True,
                    kill=lambda *a: None, now=now + 10 + i, up_since=0)
    assert restarts == [1]  # not again within the gap
    health.tick(office, {}, read=_read(97), restart=lambda: restarts.append(1) or True,
                kill=lambda *a: None, now=now + health.RESTART_GAP + 100, up_since=0)
    assert restarts == [1, 1]


def test_three_builds_in_a_row_with_no_room_lead_to_one_restart(office):
    restarts = []
    for _ in range(3):
        health.note_eagain(office)
    health.tick(office, {}, read=_read(10), restart=lambda: restarts.append(1) or True, now=2_000_000.0, up_since=0)
    assert restarts == [1] and health.load(office)["eagain_in_a_row"] == 0
    health.note_eagain(office)
    health.note_ok(office)
    assert health.load(office)["eagain_in_a_row"] == 0


def test_the_restart_goes_to_hugging_face_with_the_spaces_own_token():
    sent = []
    assert health.restart_space({"SPACE_ID": "someone/office", "HF_TOKEN": "hf_made_up\n"},
                                post=lambda url, h: sent.append((url, h)) or 200)
    assert sent == [("https://huggingface.co/api/spaces/someone/office/restart", {"Authorization": "Bearer hf_made_up"})]
    assert not health.restart_space({"SPACE_ID": "someone/office"}, post=lambda *a: 200)
    assert not health.restart_space({"SPACE_ID": "someone/office", "HF_TOKEN": "x"}, post=lambda *a: 401)


def test_readings_count_processes_threads_and_limits(tmp_path):
    proc, cg = tmp_path / "proc", tmp_path / "cg"
    for pid, state, threads in (("1", "S", 40), ("7", "Z", 1)):
        (proc / pid).mkdir(parents=True)
        (proc / pid / "stat").write_text(f"{pid} (python x) {state} 0 0")
        (proc / pid / "status").write_text(f"Name: x\nThreads:\t{threads}\n")
    (proc / "self").mkdir()
    (proc / "self" / "status").write_text("Threads:\t40\n")
    cg.mkdir()
    (cg / "pids.max").write_text("50\n")
    (cg / "memory.current").write_text("900\n")
    (cg / "memory.max").write_text("1000\n")
    r = health.readings(str(proc), str(cg))
    assert r["tasks"] == 41 and r["task_cap"] == 50 and r["zombies"] == 1 and r["threads_here"] == 40
    assert health.share(r) == pytest.approx(0.9)
    assert health.is_eagain(OSError(11, "x")) and health.is_eagain("[Errno 11] Resource temporarily unavailable")
    assert not health.is_eagain("assert 1 == 2")


def test_a_restored_copy_of_the_state_never_restarts_the_space_again(office, tmp_path):
    import shutil
    from office_os.agency.store import agency_root
    root, saved = Path(agency_root(office)), tmp_path / "dataset"
    restarts = []
    for _ in range(3):
        health.note_eagain(office)
    save = lambda: shutil.copytree(root, saved, dirs_exist_ok=True)  # what the Space's save does
    health.tick(office, {}, read=_read(10), save=save, restart=lambda: restarts.append(1) or True,
                now=3_000_000.0, up_since=0)
    assert restarts == [1]
    for start in range(1, 5):  # the disk is wiped on each restart and the saved copy comes back
        shutil.rmtree(root)
        shutil.copytree(saved, root)
        health.tick(office, {}, read=_read(10), save=save, restart=lambda: restarts.append(1) or True,
                    now=3_000_000.0 + start * 60, up_since=3_000_000.0 + start * 60 - 30)
    assert restarts == [1]


def test_no_self_restart_while_this_process_is_young_whatever_the_file_says(office):
    restarts = []
    for _ in range(5):
        health.note_eagain(office)
    health.tick(office, {}, read=_read(99), restart=lambda: restarts.append(1) or True, now=4_000_000.0,
                up_since=4_000_000.0 - 60)
    assert restarts == [] and health.fewer(office, now=4_000_000.0)
    health.fresh_start(office)
    assert health.load(office)["eagain_in_a_row"] == 0


def test_a_thread_pool_that_cant_start_a_thread_counts_as_no_room():
    assert health.is_eagain("RuntimeError: can't start new thread")
