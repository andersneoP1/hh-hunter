from hh_hunter.config import local_root, prepare


def test_local_directories(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    root = prepare(local_root())
    assert root == tmp_path / "HHHunter"
    assert prepare(root) == root
    assert {p.name for p in root.iterdir()} == {"logs", "data", "exports", "backups"}
