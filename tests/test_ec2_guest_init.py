"""GuestInit runs inside an existing instance container when that container starts."""

import ministack.services.ec2 as ec2

_PATH = "/usr/local/sbin/paseo-guest-init.sh"


class _Box:
    def __init__(self):
        self.calls = []

    def exec_run(self, cmd, detach=False, **_kwargs):
        self.calls.append((list(cmd), detach))

        class _Result:
            exit_code = 0

        return _Result()


class _Client:
    def __init__(self, box):
        self._box = box
        self.containers = self

    def get(self, ref):
        assert ref == "cid-1"
        return self._box


def _event(instance_id, when, *, name="ministack-ec2-000000000000-us-east-1-i-abc", ministack="ec2"):
    return {
        "Action": "start",
        "id": "cid-1",
        "timeNano": when,
        "Actor": {
            "ID": "cid-1",
            "Attributes": {
                "name": name,
                "ministack": ministack,
                "instance_id": instance_id,
            },
        },
    }


def _arm(monkeypatch, instance_id, tag):
    box = _Box()
    monkeypatch.setattr(ec2, "_get_docker", lambda: _Client(box))
    ec2._instances[instance_id] = {
        "InstanceId": instance_id,
        "State": {"Name": "running"},
        "VmManager": "docker",
    }
    if tag is None:
        ec2._tags.pop(instance_id, None)
    else:
        ec2._tags[instance_id] = [{"Key": "GuestInit", "Value": tag}]
    seen = getattr(ec2, "_guest_init_seen", None)
    if seen is not None:
        seen.clear()
    return box


def _drop(instance_id):
    ec2._instances.pop(instance_id, None)
    ec2._tags.pop(instance_id, None)
    seen = getattr(ec2, "_guest_init_seen", None)
    if seen is not None:
        seen.clear()


def test_guest_init_runs_the_tagged_path_once_per_container_start(monkeypatch):
    instance_id = "i-guestinit"
    box = _arm(monkeypatch, instance_id, _PATH)
    try:
        assert ec2.dispatch_guest_init(_event(instance_id, 100)) is True
        assert ec2.dispatch_guest_init(_event(instance_id, 100)) is False
        assert box.calls == [([_PATH], True)]
        assert ec2.dispatch_guest_init(_event(instance_id, 200)) is True
        assert box.calls == [([_PATH], True), ([_PATH], True)]
    finally:
        _drop(instance_id)


def test_guest_init_skips_a_container_without_the_tag(monkeypatch):
    instance_id = "i-notag"
    box = _arm(monkeypatch, instance_id, None)
    try:
        assert ec2.dispatch_guest_init(_event(instance_id, 100)) is False
        assert box.calls == []
    finally:
        _drop(instance_id)


def test_guest_init_refuses_a_path_that_is_not_a_plain_absolute_file(monkeypatch):
    instance_id = "i-badpath"
    box = _arm(monkeypatch, instance_id, "/tmp/init.sh; rm -rf /")
    try:
        assert ec2.dispatch_guest_init(_event(instance_id, 100)) is False
        assert box.calls == []
    finally:
        _drop(instance_id)


def test_guest_init_ignores_a_container_that_is_not_an_instance(monkeypatch):
    instance_id = "i-other"
    box = _arm(monkeypatch, instance_id, _PATH)
    try:
        event = _event(instance_id, 100, name="ministack", ministack="rds")
        assert ec2.dispatch_guest_init(event) is False
        assert box.calls == []
    finally:
        _drop(instance_id)
