import json
import os

from dockerdeck import docker
from dockerdeck.docker import Container, Mount

ANON = "ab" * 32


def make(name="a", cid="1", state="exited", mounts=(), **kw):
    return Container(id=cid, name=name, image="img", state=state, mounts=tuple(mounts), **kw)


def bind(path):
    return Mount("bind", str(path), "/x")


def test_parse_inspect():
    data = [{"Id": "abc", "Name": "/web", "Config": {"Image": "nginx", "Labels": {"com.docker.compose.project": "p"}},
             "State": {"Status": "running"}, "HostConfig": {"RestartPolicy": {"Name": "unless-stopped"}},
             "NetworkSettings": {"Ports": {"80/tcp": [{"HostPort": "8080"}, {"HostPort": "8080"}], "443/tcp": None}},
             "Mounts": [{"Type": "volume", "Name": ANON, "Source": "/v", "Destination": "/d"}]}]
    c, = docker.parse_inspect(json.dumps(data))
    assert (c.name, c.running, c.autostart, c.ports, c.compose_project) == ("web", True, True, "8080→80/tcp", "p")
    assert c.mounts[0].anonymous


def test_commands():
    assert docker.cmd_autostart("a", True) == ["docker", "update", "--restart=always", "a"]
    assert docker.cmd_autostart("a", False) == ["docker", "update", "--restart=no", "a"]
    assert docker.delete_commands(make(state="running"), True, ["v"]) == [
        ["docker", "stop", "a"], ["docker", "rm", "--volumes", "a"], ["docker", "volume", "rm", "v"]]
    assert docker.delete_commands(make(), False, []) == [["docker", "rm", "a"]]
    assert docker.delete_commands(make(state="running", auto_remove=True), False, []) == [["docker", "stop", "a"]]
    assert docker.cmd_rmdir("/x y", as_root=True) == ["pkexec", "rm", "-rf", "--one-file-system", "--", "/x y"]


def test_only_ordinary_data_folders_may_be_deleted(tmp_path):
    home = tmp_path / "home"
    for d in ("data", "proj/.git", "many/repo/.git", "Documents", ".config", ".ssh/x", "shared/sub", "compose/data"):
        (home / d).mkdir(parents=True)
    (home / "file.conf").write_text("x")
    (home / "link").symlink_to(home / "data")
    c = make(compose_dir=str(home / "compose"))
    other = make("b", "2", mounts=[bind(home / "shared" / "sub")])

    def reason(p):
        return docker.folder_block_reason(str(p), c, [c, other], home=str(home))

    assert reason(home / "data") == ""
    assert reason(home / "compose" / "data") == ""
    for blocked in (home, home.parent, home / "proj", home / "many", home / "Documents", home / ".config", home / ".ssh" / "x",
                    home / "file.conf", home / "link", home / "missing", home / "shared", home / "shared" / "sub",
                    home / "compose", "/", "/etc", "/var/lib/docker", "/usr/share", "/tmp", "/home", "relative",
                    f"{home}/data/../data"):
        assert reason(blocked), blocked


def test_volume_users():
    v = Mount("volume", "/v", "/x", "data")
    a, b = make(mounts=[v]), make("b", "2", mounts=[v])
    assert docker.volume_users("data", a, [a, b]) == ["b"]
    assert docker.volume_users("data", a, [a]) == []
