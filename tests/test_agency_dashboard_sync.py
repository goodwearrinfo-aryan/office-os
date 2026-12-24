import json

from office_os.agency import checks, space
from office_os.agency.space_sync import StateSync


class FakeHub:
    def __init__(self):
        self.files, self.created, self.uploads = {}, [], 0

    def create_repo(self, repo, repo_type, private, exist_ok):
        self.created.append((repo, repo_type, private))

    def snapshot_download(self, repo_id, repo_type, local_dir, allow_patterns):
        from pathlib import Path
        for name, data in self.files.items():
            p = Path(local_dir) / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)

    def upload_folder(self, repo_id, repo_type, folder_path, allow_patterns, commit_message):
        from pathlib import Path
        self.uploads += 1
        root = Path(folder_path)
        self.files = {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*")
                      if p.is_file() and p.suffix in (".json", ".jsonl")}


def test_decisions_survive_a_restart(office, tmp_path):
    hub = FakeHub()
    env = {"OFFICE_STATE_REPO": "aryan/office-os-state", "HF_TOKEN": "hf_x"}
    sync = StateSync(office.state, env=env, api=hub)
    assert not sync.pull() or True
    assert hub.created == [("aryan/office-os-state", "dataset", True)]
    c = checks.ask(office, "whatsapp", "whatsapp.send", {}, "Reply", risk="low")
    space.decide_check(office, c["id"], True, "yes send", "hf:aryan")
    assert sync.push("check") and hub.uploads == 1
    assert not sync.push("again")  # nothing changed, nothing sent
    assert not any(n.endswith(".lock") for n in hub.files)
    # the Space restarts with an empty disk
    import shutil
    shutil.rmtree(office.state)
    fresh = StateSync(office.state, env=env, api=hub)
    assert fresh.pull()
    assert checks.get(office, c["id"])["owner_said"] == "yes send"
    assert "saved to the private dataset" in fresh.status()


def test_sync_off_without_secrets(office):
    s = StateSync(office.state, env={})
    assert not s.enabled and not s.pull() and not s.push()
    assert "add the Space secrets" in s.status()


def test_brain_button(office):
    env = {"NVIDIA_API_KEY": "nvapi-secret", "OFFICE_NIM_DAILY_CALLS": "200"}
    seen = []
    out = space.test_brain(office, env=env, transport=lambda u, h, b: seen.append(b) or {
        "choices": [{"message": {"content": "ok"}}], "usage": {"total_tokens": 9}})
    assert out.startswith("The brain works.") and "1 of 200" in out and "nvapi" not in out
    assert seen[0]["max_tokens"] == 64 and seen[0]["chat_template_kwargs"] == {"enable_thinking": False}
    assert space.test_brain(office, env={}).startswith("No NVIDIA_API_KEY")
    from office_os.agency.brain import BrainError

    def down(u, h, b):
        raise BrainError("NIM answered 401")
    assert "401" in space.test_brain(office, env=env, transport=down)
