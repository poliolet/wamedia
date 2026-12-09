"""Disabled controls and synthetic-only filesystem/process contract tests.

No main or executable dispatch exists. Activation always denies internally.
Contracts cannot establish host enforcement, protected-head authenticity or an
exact runtime read closure; these remain required before any later preflight.
"""
import hashlib
import json
import os
from pathlib import PurePosixPath
import re
import stat
from types import MappingProxyType


STATES = ("LOCKED", "PREFLIGHT_VERIFIED", "ROOTS_PREPARED", "TOOLS_PROVISIONED",
          "BUILD_A_COMPLETE", "BUILD_B_COMPLETE", "CHILDREN_REAPED",
          "OUTPUTS_QUARANTINED", "STATIC_REVIEW_PENDING")
STAGES = ("pip_wheel_bootstrap", "isolated_setuptools_target",
          "source_copy_verification", "build_A", "build_B", "static_output_inspection")
LIMITS = MappingProxyType(dict(active_builds=1, wall_seconds=600,
    whole_build_wall_seconds=1500, whole_workspace_bytes=2147483648,
    memory_bytes=1073741824, processes=64, disk_bytes=536870912,
    output_wheels=1, log_bytes=1048576, archive_members=10000,
    member_bytes=16777216, archive_bytes=67108864))
EXTERNAL = ("kernel_network_denied", "workspace_profile_confined",
            "credentials_hidden", "host_ipc_hidden", "resource_enforcement_ready")
SUBROOTS = ("source", "tool-target", "build", "tmp", "cache", "home", "logs",
            "output", "quarantine")
FIELDS = frozenset(("schema_version", "baseline_commit", "plan_sha256",
    "residual_policy_commit", "bindings", "execution_authorized",
    "build_authorized", "commands", "environment", "limits", "contracts"))
BINDINGS = frozenset(("artifacts", "toolchain", "interpreter", "residuals",
                      "environment", "profile"))
ERRORS = frozenset(("E_GATE", "E_SCHEMA", "E_HASH", "E_DRIFT", "E_PATH",
    "E_INPUT", "E_ENV", "E_LIMIT", "E_STATE", "E_CHAIN", "E_ATOMIC",
    "E_FAKE", "E_CLEANUP", "E_EXTERNAL"))


class SupervisorError(Exception):
    """Finite, path-free diagnostics even for untrusted exception text."""
    def __init__(self, code):
        self.code = code if type(code) is str and code in ERRORS else "E_SCHEMA"
        super().__init__(self.code)


def fail(code):
    raise SupervisorError(code) from None


def canonical(value):
    """Deterministic JSON bytes for ordinary JSON data; never evaluate text."""
    try:
        return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=True,
                           allow_nan=False) + "\n").encode("ascii")
    except (TypeError, ValueError, RecursionError):
        fail("E_SCHEMA")


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def _freeze(value):
    if type(value) is dict:
        return MappingProxyType({k: _freeze(v) for k, v in value.items()})
    if type(value) is list:
        return tuple(_freeze(v) for v in value)
    return value


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            fail("E_SCHEMA")
        result[key] = value
    return result


def _hex(value, length):
    return type(value) is str and re.fullmatch("[0-9a-f]{%d}" % length, value)


def check_environment(environment, expected):
    allowed = {"HOME", "TMPDIR", "LANG", "LC_ALL", "TZ", "PIP_CONFIG_FILE",
               "SOURCE_DATE_EPOCH", "SETUPTOOLS_USE_DISTUTILS", "CC", "AR", "LDSHARED"}
    fixed = dict(LANG="C", LC_ALL="C", TZ="UTC", PIP_CONFIG_FILE="/dev/null",
                 SETUPTOOLS_USE_DISTUTILS="local")
    if (type(environment) is not dict or set(environment) - allowed or
            environment != expected or any(environment.get(k) != v for k, v in fixed.items()) or
            any(type(v) is not str or not v or "\x00" in v for v in environment.values())):
        fail("E_ENV")
    return _freeze(environment)


def check_limits(observed, ceilings=LIMITS):
    if (not isinstance(observed, (dict, MappingProxyType)) or
            not isinstance(ceilings, (dict, MappingProxyType)) or
            set(observed) != set(LIMITS) or set(ceilings) != set(LIMITS)):
        fail("E_LIMIT")
    for key, maximum in ceilings.items():
        if type(maximum) is not int or not 0 < maximum <= LIMITS[key]:
            fail("E_LIMIT")
        value = observed[key]
        if type(value) is not int or not 0 <= value <= maximum:
            fail("E_LIMIT")


def validate_lock(raw, expected_sha256, expected_document):
    """Validate bytes against separately reviewed, trusted expected data.

    The caller-supplied pin is not a new authority: even a wholly invented valid
    lock cannot enable execution. Production bindings are recorded in the lock.
    """
    if type(raw) is not bytes or len(raw) > 1048576 or not _hex(expected_sha256, 64):
        fail("E_SCHEMA")
    if sha256(raw) != expected_sha256:
        fail("E_HASH")
    try:
        document = json.loads(raw, object_pairs_hook=_pairs,
                              parse_constant=lambda _: fail("E_SCHEMA"))
    except (ValueError, UnicodeError, RecursionError):
        fail("E_SCHEMA")
    if type(document) is not dict or set(document) != FIELDS:
        fail("E_SCHEMA")
    if type(document["schema_version"]) is not int or document["schema_version"] != 1:
        fail("E_SCHEMA")
    if (document["execution_authorized"] is not False or
            document["build_authorized"] is not False):
        fail("E_GATE")
    for key, width in (("baseline_commit", 40), ("residual_policy_commit", 40),
                       ("plan_sha256", 64)):
        if not _hex(document[key], width):
            fail("E_SCHEMA")
    bindings = document["bindings"]
    if type(bindings) is not dict or set(bindings) != BINDINGS or any(
            type(value) not in (dict, list) or not value for value in bindings.values()):
        fail("E_SCHEMA")
    limits = document["limits"]
    if type(limits) is not dict:
        fail("E_SCHEMA")
    check_limits(limits)
    if any(v == 0 for v in limits.values()):
        fail("E_LIMIT")
    check_environment(document["environment"], document["environment"])
    commands = document["commands"]
    if type(commands) is not list or len(commands) != len(STAGES):
        fail("E_SCHEMA")
    for stage, command in zip(STAGES, commands):
        if (type(command) is not dict or set(command) != {"stage", "argv", "status"}
                or command["stage"] != stage or command["status"] != "not_run"
                or type(command["argv"]) is not list or not command["argv"]
                or any(type(arg) is not str or not arg or "\x00" in arg
                       for arg in command["argv"])):
            fail("E_SCHEMA")
    contracts = document["contracts"]
    if (type(contracts) is not dict or
            contracts.get("external_preconditions") != list(EXTERNAL)):
        fail("E_SCHEMA")
    if canonical(document) != canonical(expected_document):
        fail("E_DRIFT")
    return _freeze(document)


class Supervisor:
    """Only inert validation. No argument, config or environment enables work."""
    __slots__ = ()

    @property
    def execution_authorized(self):
        return False

    @property
    def build_authorized(self):
        return False

    @property
    def dry_preflight_authorized(self):
        return False

    @property
    def confinement_activation_authorized(self):
        return False

    def request(self, stage, **overrides):
        _deny_activation()

    def validate(self, raw, expected_sha256, expected_document, observations,
                 external_assertions):
        lock = validate_lock(raw, expected_sha256, expected_document)
        if canonical(observations) != canonical(expected_document["bindings"]):
            fail("E_DRIFT")
        if (type(external_assertions) is not dict or set(external_assertions) != set(EXTERNAL)
                or any(value is not True for value in external_assertions.values())):
            fail("E_EXTERNAL")
        return lock, "LOCKED"


class RealProcessAdapter:
    """Unimplemented canary interface; no process primitive exists in this file."""
    __slots__ = ()
    calls = 0

    def spawn(self, *args, **kwargs):
        type(self).calls += 1
        fail("E_GATE")


def _relative(path):
    if (type(path) is not str or not path or "\\" in path or ":" in path
            or any(ord(c) < 32 or ord(c) == 127 for c in path)):
        fail("E_PATH")
    parts = path.split("/")
    if any(part in ("", ".", "..") for part in parts):
        fail("E_PATH")
    return parts


def _identity(info):
    return (info.st_dev, info.st_ino, info.st_uid, stat.S_IMODE(info.st_mode),
            info.st_nlink, info.st_size, info.st_mtime_ns, info.st_ctime_ns,
            "directory" if stat.S_ISDIR(info.st_mode) else "regular")


def _directory(info, device):
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
            or stat.S_IMODE(info.st_mode) != 0o700 or info.st_dev != device):
        fail("E_PATH")


def inspect_input(root, relative, expected_hash, max_bytes):
    """Read-only snapshot beneath an already trusted private root descriptor.

    Walks relative components with O_NOFOLLOW. The root is caller-held and must
    itself have been anchored by the external supervisor. This is a snapshot,
    not a promise against later mutation; future use requires retained FDs and
    before/after verification. No artifact content is interpreted.
    """
    parts = _relative(relative)
    if (type(root) is not int or not _hex(expected_hash, 64) or
            type(max_bytes) is not int or not 0 <= max_bytes <= 33554432):
        fail("E_INPUT")
    descriptors = []
    links = []
    try:
        parent = os.dup(root)
        descriptors.append(parent)
        anchor = os.fstat(parent)
        _directory(anchor, anchor.st_dev)
        for part in parts[:-1]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
            descriptors.append(child)
            info = os.fstat(child)
            _directory(info, anchor.st_dev)
            links.append((parent, part, _identity(info)))
            parent = child
        descriptor = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        descriptors.append(descriptor)
        before = os.fstat(descriptor)
        if (not stat.S_ISREG(before.st_mode) or before.st_uid != os.getuid() or
                before.st_dev != anchor.st_dev or before.st_nlink != 1 or
                stat.S_IMODE(before.st_mode) != 0o400 or before.st_size > max_bytes):
            fail("E_INPUT")
        digest = hashlib.sha256()
        total = 0
        while True:
            block = os.read(descriptor, min(65536, max_bytes - total + 1))
            if not block:
                break
            total += len(block)
            if total > max_bytes:
                fail("E_LIMIT")
            digest.update(block)
        links.append((parent, parts[-1], _identity(before)))
        if _identity(os.fstat(descriptor)) != _identity(before) or digest.hexdigest() != expected_hash:
            fail("E_DRIFT")
        for directory, name, identity in links:
            if _identity(os.stat(name, dir_fd=directory, follow_symlinks=False)) != identity:
                fail("E_DRIFT")
        if _identity(os.fstat(descriptors[0])) != _identity(anchor):
            fail("E_DRIFT")
        return (relative, _identity(before), digest.hexdigest(), total)
    except OSError:
        fail("E_PATH")
    finally:
        for descriptor in reversed(descriptors):
            os.close(descriptor)


def inspect_empty_root(root):
    """Inspect invented owned roots only; never create or delete anything."""
    if type(root) is not int:
        fail("E_PATH")
    try:
        info = os.fstat(root)
        _directory(info, info.st_dev)
        if os.listdir(root):
            fail("E_PATH")
        return _identity(info)
    except OSError:
        fail("E_PATH")


def plan_roots(run_id):
    """Data only. Future entropy generation/exclusive mkdir remains not_run."""
    if type(run_id) is not str or not re.fullmatch("[0-9a-f]{32}", run_id):
        fail("E_PATH")
    prefix = ".agent-runtime/tmp/" + run_id
    return tuple(f"{prefix}/{run}/{subroot}" for run in ("A", "B") for subroot in SUBROOTS)


def cleanup_decision(ledger, observed, *, children_reaped):
    """Return an owned-path plan; never remove filesystem objects.

    Ledger/observed are exact relative path -> identity tuples. Future real
    cleanup must revalidate each FD and unlink only explicit leaf entries.
    """
    if type(ledger) is not dict or type(observed) is not dict:
        fail("E_CLEANUP")
    if children_reaped is not True or not ledger or ledger != observed:
        return "QUARANTINE"
    identities = set()
    anchors = set()
    for path, identity in ledger.items():
        parts = _relative(path)
        if (len(parts) < 5 or parts[:2] != [".agent-runtime", "tmp"] or
                not re.fullmatch("[0-9a-f]{32}", parts[2]) or parts[3] not in ("A", "B") or
                parts[4] not in SUBROOTS):
            return "QUARANTINE"
        anchors.add(parts[2])
        if (type(identity) is not tuple or len(identity) != 9 or identity[0:2] in identities
                or any(type(value) is not int or value < 0 for value in identity[:8])
                or identity[2] != os.getuid() or identity[8] not in ("directory", "regular")):
            return "QUARANTINE"
        if ((identity[8] == "directory" and (identity[3] != 0o700 or identity[4] < 2)) or
                (identity[8] == "regular" and (identity[3] not in (0o400, 0o600) or identity[4] != 1))):
            return "QUARANTINE"
        identities.add(identity[0:2])
    if len(anchors) != 1 or len({value[0] for value in ledger.values()}) != 1:
        return "QUARANTINE"
    return tuple(sorted(ledger, key=lambda path: (-len(PurePosixPath(path).parts), path)))


class SyntheticProcessAdapter:
    """Injected fake: records symbolic events and has no spawn operation."""
    __slots__ = ("children", "events")

    def __init__(self, children=1):
        if type(children) is not int or not 0 <= children <= 64:
            fail("E_FAKE")
        self.children = children
        self.events = []

    def cancel_and_reap(self, remaining=0):
        if type(remaining) is not int or not 0 <= remaining <= self.children:
            fail("E_FAKE")
        self.events.extend(("terminate_group", "grace_deadline", "kill_group", "reap_all"))
        self.children = remaining


class SyntheticJournal:
    """In-memory atomic CAS model, not durable filesystem persistence."""
    __slots__ = ("records",)

    def __init__(self):
        self.records = ()

    def append(self, previous, record, *, fail_before_commit=False):
        current = self.records[-1]["hash"] if self.records else "0" * 64
        if previous != current:
            fail("E_ATOMIC")
        proposed = self.records + (_freeze(record),)
        verify_chain(proposed)
        if fail_before_commit:
            fail("E_ATOMIC")
        self.records = proposed


def verify_chain(records):
    previous = "0" * 64
    if type(records) not in (tuple, list) or len(records) > len(STATES):
        fail("E_CHAIN")
    for index, record in enumerate(records):
        if (not isinstance(record, (dict, MappingProxyType)) or
                set(record) != {"seq", "state", "previous", "evidence_sha256", "hash"}):
            fail("E_CHAIN")
        body = {key: record[key] for key in ("seq", "state", "previous", "evidence_sha256")}
        if (type(record["seq"]) is not int or record["seq"] != index or
                record["state"] != STATES[index] or record["previous"] != previous or
                not _hex(record["evidence_sha256"], 64) or
                record["hash"] != sha256(canonical(body))):
            fail("E_CHAIN")
        previous = record["hash"]
    return previous


def persist_synthetic_journal(root, records, previous_identity=None, *, fail_before_commit=False):
    """Atomically publish one synthetic record in an exclusively held test root.

    Caller retains the private directory FD; no path is accepted. A fixed
    exclusive pending file is the single-writer guard. Known previous inode,
    full prefix chain and no-follow checks reject stale/foreign state. Future
    production use still needs confinement excluding concurrent hostile writes.
    Never called by Supervisor. No recursive cleanup or root creation occurs.
    """
    if type(root) is not int:
        fail("E_ATOMIC")
    verify_chain(records)
    raw = canonical([dict(row) for row in records])
    if not records or len(raw) > 65536:
        fail("E_CHAIN")
    pending = None
    pending_identity = None
    published = False
    try:
        anchor = os.fstat(root)
        _directory(anchor, anchor.st_dev)
        entries = os.listdir(root)
        if entries != ([] if previous_identity is None else ["state.json"]):
            fail("E_ATOMIC")
        if previous_identity is None:
            if len(records) != 1:
                fail("E_CHAIN")
        else:
            descriptor = os.open("state.json", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=root)
            try:
                info = os.fstat(descriptor)
                if (_identity(info) != previous_identity or info.st_nlink != 1 or
                        not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o600 or
                        info.st_size > 65536 or info.st_uid != os.getuid() or info.st_dev != anchor.st_dev):
                    fail("E_ATOMIC")
                old_raw = os.read(descriptor, 65537)
                if _identity(os.fstat(descriptor)) != previous_identity:
                    fail("E_ATOMIC")
                old = json.loads(old_raw, object_pairs_hook=_pairs)
                if old_raw != canonical(old):
                    fail("E_ATOMIC")
                verify_chain(old)
                if canonical(old) != canonical([dict(row) for row in records[:-1]]):
                    fail("E_CHAIN")
            finally:
                os.close(descriptor)
        pending = os.open(".pending", os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                          0o600, dir_fd=root)
        pending_identity = _identity(os.fstat(pending))[:2]
        view = memoryview(raw)
        while view:
            written = os.write(pending, view)
            if written <= 0:
                fail("E_ATOMIC")
            view = view[written:]
        os.fsync(pending)
        if fail_before_commit:
            fail("E_ATOMIC")
        pending_info = os.fstat(pending)
        if (not stat.S_ISREG(pending_info.st_mode) or pending_info.st_nlink != 1 or
                pending_info.st_uid != os.getuid() or pending_info.st_dev != anchor.st_dev or
                stat.S_IMODE(pending_info.st_mode) != 0o600 or pending_info.st_size != len(raw) or
                _identity(os.stat(".pending", dir_fd=root, follow_symlinks=False)) != _identity(pending_info)):
            fail("E_ATOMIC")
        if previous_identity is not None:
            if _identity(os.stat("state.json", dir_fd=root, follow_symlinks=False)) != previous_identity:
                fail("E_ATOMIC")
            os.replace(".pending", "state.json", src_dir_fd=root, dst_dir_fd=root)
        else:
            # Atomic first publication must not replace a foreign racing file.
            os.link(".pending", "state.json", src_dir_fd=root, dst_dir_fd=root, follow_symlinks=False)
            os.unlink(".pending", dir_fd=root)
        published = True
        os.fsync(root)
        final = os.fstat(pending)
        if (not stat.S_ISREG(final.st_mode) or final.st_nlink != 1 or
                final.st_uid != os.getuid() or final.st_dev != anchor.st_dev or
                stat.S_IMODE(final.st_mode) != 0o600 or final.st_size != len(raw) or
                os.pread(pending, len(raw) + 1, 0) != raw or
                _identity(os.fstat(pending)) != _identity(final) or
                _identity(os.stat("state.json", dir_fd=root, follow_symlinks=False)) != _identity(final)):
            fail("E_ATOMIC")
        return _identity(final)
    except (OSError, ValueError, UnicodeError, RecursionError):
        fail("E_ATOMIC")
    finally:
        if pending is not None:
            os.close(pending)
            if not published:
                try:
                    info = os.stat(".pending", dir_fd=root, follow_symlinks=False)
                    if _identity(info)[:2] == pending_identity and stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
                        os.unlink(".pending", dir_fd=root)
                except OSError:
                    pass  # Ambiguous residue is quarantined, never recursively removed.


class SyntheticLifecycle:
    """Explicitly fake future transitions, never a Supervisor execution API."""
    __slots__ = ("adapter", "journal", "quarantined", "cancelled")

    def __init__(self, adapter, journal):
        if type(adapter) is not SyntheticProcessAdapter or type(journal) is not SyntheticJournal or journal.records:
            fail("E_FAKE")
        self.adapter, self.journal = adapter, journal
        self.quarantined = False
        self.cancelled = False
        self._append("LOCKED")

    def _append(self, state, fail_before_commit=False, evidence=None):
        previous = verify_chain(self.journal.records)
        if evidence is None:
            evidence = {"kind": "synthetic_only", "status": "not_run"}
        encoded = canonical(evidence)
        if len(encoded) > 65536:
            fail("E_LIMIT")
        body = dict(seq=len(self.journal.records), state=state, previous=previous,
                    evidence_sha256=sha256(encoded))
        self.journal.append(previous, dict(body, hash=sha256(canonical(body))),
                            fail_before_commit=fail_before_commit)

    def advance(self, state, *, verified, fail_before_commit=False, evidence=None):
        index = len(self.journal.records)
        if self.cancelled or verified is not True or index >= len(STATES) or state != STATES[index]:
            fail("E_STATE")
        if state == "CHILDREN_REAPED" and self.adapter.children != 0:
            fail("E_STATE")
        if state == "STATIC_REVIEW_PENDING" and not self.quarantined:
            fail("E_STATE")
        self._append(state, fail_before_commit, evidence)
        if state == "OUTPUTS_QUARANTINED":
            self.quarantined = True

    def cancel(self, remaining=0):
        SyntheticProcessAdapter.cancel_and_reap(self.adapter, remaining)
        self.cancelled = True
        self.quarantined = True
        return "QUARANTINE"


GATES = ("execution_authorized", "build_authorized", "dry_preflight_authorized",
         "confinement_activation_authorized")


def _deny_activation(*args, **kwargs):
    """Irreversible in this reviewed source: no token or caller state is read."""
    fail("E_GATE")


class ActivationAdapter:
    """Disabled real-adapter boundary. No OS process/activation implementation.

    Direct calls, inherited API use and injected adapters cannot dispatch through
    this class. Supplying a Python replacement module is outside this trust model.
    A later separately reviewed implementation must preserve this internal gate.
    """
    __slots__ = ()
    execution_authorized = property(lambda self: False)
    build_authorized = property(lambda self: False)
    dry_preflight_authorized = property(lambda self: False)
    confinement_activation_authorized = property(lambda self: False)

    def activate(self, *args, **kwargs):
        _deny_activation()

    def launch(self, *args, **kwargs):
        _deny_activation()

    def terminate(self, *args, **kwargs):
        _deny_activation()

    def reap(self, *args, **kwargs):
        _deny_activation()


def validate_preparation(raw, expected_sha256, expected_document):
    """Inert exact review-pin comparison; never probes the host or authorizes."""
    if type(raw) is not bytes or len(raw) > 1048576 or not _hex(expected_sha256, 64):
        fail("E_SCHEMA")
    if sha256(raw) != expected_sha256:
        fail("E_HASH")
    try:
        doc = json.loads(raw, object_pairs_hook=_pairs,
                         parse_constant=lambda _: fail("E_SCHEMA"))
    except (ValueError, UnicodeError, RecursionError):
        fail("E_SCHEMA")
    if type(doc) is not dict or type(expected_document) is not dict:
        fail("E_SCHEMA")
    if any(doc.get(key) is not False for key in GATES):
        fail("E_GATE")
    if (type(doc.get("schema_version")) is not int or doc["schema_version"] != 1
            or not _hex(doc.get("baseline_commit"), 40)
            or not _hex(doc.get("prior_lock_sha256"), 64)
            or type(doc.get("bindings")) is not dict or not doc["bindings"]):
        fail("E_SCHEMA")
    if raw != canonical(doc) or canonical(doc) != canonical(expected_document):
        fail("E_DRIFT")
    return _freeze(doc)


def _absolute(value):
    if (type(value) is not str or not value.startswith("/") or value == "/"
            or "$" in value or "{" in value or "}" in value):
        fail("E_PATH")
    _relative(value[1:])
    return value


def _exact(value, expected):
    if canonical(value) != canonical(expected):
        fail("E_DRIFT")


def validate_launch(contract, expected):
    """Closed child-launch data, never a launcher, resolver or backend importer.

    Expected must be independently reviewed. Identities are observations, not
    a substitute for retained descriptors and externally enforced confinement.
    """
    fields = {"argv", "executable_sha256", "environment", "cwd_identity",
              "cwd", "pass_fds", "stdin", "log_mode", "umask", "new_session",
              "parent_death", "descendants", "backend", "backend_target",
              "backend_sha256", "launcher_sha256", "fd_roles", "source_identity", "input_sha256", "status"}
    if type(contract) is not dict or set(contract) != fields:
        fail("E_SCHEMA")
    argv = contract["argv"]
    if (type(argv) is not list or len(argv) < 5 or len(argv) > 64
            or any(type(arg) is not str or not arg or "\x00" in arg or "$" in arg
                   or "{" in arg or "}" in arg for arg in argv)):
        fail("E_INPUT")
    _absolute(argv[0])
    if argv[1:4] != ["-I", "-S", "-B"]:
        fail("E_INPUT")
    _absolute(argv[4])
    for key in ("executable_sha256", "launcher_sha256", "backend_sha256", "input_sha256"):
        if not _hex(contract[key], 64):
            fail("E_HASH")
    for key in ("cwd", "backend_target"):
        _absolute(contract[key])
    for key in ("cwd_identity", "source_identity"):
        if (type(contract[key]) is not list or len(contract[key]) != 3
                or any(type(x) is not int or x < 0 for x in contract[key])):
            fail("E_INPUT")
    descriptors = contract["pass_fds"]
    if (type(descriptors) is not list or not descriptors or len(descriptors) > 16
            or any(type(fd) is not int or fd < 3 for fd in descriptors)
            or len(set(descriptors)) != len(descriptors)):
        fail("E_INPUT")
    roles = contract["fd_roles"]
    if (type(roles) is not dict or set(roles) != {"cwd", "source", "tools", "output", "stdout", "stderr"}
            or any(type(fd) is not int or fd < 3 for fd in roles.values())
            or len(set(roles.values())) != 6 or sorted(roles.values()) != descriptors):
        fail("E_INPUT")
    tail = ["build_wheel", "--backend", "setuptools.build_meta", "--target", contract["backend_target"],
            "--source-fd", str(roles["source"]), "--output-fd", str(roles["output"])]
    if argv[5:] != tail:
        fail("E_INPUT")
    fixed = dict(stdin="closed", log_mode=0o600, umask=0o077,
                 new_session=True, parent_death="kill_and_subreaper",
                 descendants="cgroup_empty_and_waitpid_complete",
                 backend="setuptools.build_meta", status="not_run")
    if any(type(contract[key]) is not type(value) or contract[key] != value
           for key, value in fixed.items()):
        fail("E_INPUT")
    if type(expected) is not dict:
        fail("E_SCHEMA")
    required_environment = {"HOME", "TMPDIR", "LANG", "LC_ALL", "TZ", "PIP_CONFIG_FILE",
                            "SOURCE_DATE_EPOCH", "SETUPTOOLS_USE_DISTUTILS", "CC", "AR", "LDSHARED"}
    if type(contract["environment"]) is not dict or set(contract["environment"]) != required_environment:
        fail("E_ENV")
    check_environment(contract["environment"], expected.get("environment", {}))
    for key in ("HOME", "TMPDIR", "AR"):
        _absolute(contract["environment"][key])
    compiler = contract["environment"]["CC"].split(" ")
    _absolute(compiler[0])
    if compiler[1:] not in ([], ["-pthread"]):
        fail("E_ENV")
    linker = contract["environment"]["LDSHARED"].split(" ")
    base = compiler + ["-shared"]
    hardening = ["-Wl,-z,noexecstack", "-Wl,-z,relro", "-Wl,-z,now",
                 "-Wl,--build-id=sha1", "-Wl,--exclude-libs,ALL"]
    if linker not in (base, base + hardening):
        fail("E_ENV")
    if not re.fullmatch("[0-9]{1,12}", contract["environment"]["SOURCE_DATE_EPOCH"]):
        fail("E_ENV")
    for value in contract["environment"].values():
        if "$" in value or "{" in value or "}" in value:
            fail("E_ENV")
    _exact(contract, expected)
    return _freeze(contract)


CONFINEMENT_CAPABILITIES = ("user_namespace", "mount_namespace", "pid_namespace",
    "network_namespace", "ipc_namespace", "seccomp", "no_new_privileges",
    "cgroup_v2_memory_pids", "private_proc", "subreaper", "quota", "pidfd")
CONFINEMENT_DENIALS = ("network", "credentials", "host_ipc", "host_proc", "ptrace",
    "devices", "setuid", "setgid", "namespace_escape", "ambient_environment")


def validate_confinement(profile, expected, capabilities):
    """Pure Linux profile validation; bool capabilities are not host evidence."""
    if (type(profile) is not dict or set(profile) != {"mechanism", "mechanism_sha256",
            "readonly", "writable", "denied", "socket_families", "capabilities",
            "activation_authorized", "status"}):
        fail("E_SCHEMA")
    _absolute(profile["mechanism"])
    if not _hex(profile["mechanism_sha256"], 64):
        fail("E_HASH")
    if (profile["activation_authorized"] is not False or profile["status"] != "not_run"
            or profile["denied"] != list(CONFINEMENT_DENIALS)
            or profile["socket_families"] != []
            or profile["capabilities"] != list(CONFINEMENT_CAPABILITIES)):
        fail("E_EXTERNAL")
    if (type(capabilities) is not dict or set(capabilities) != set(CONFINEMENT_CAPABILITIES)
            or any(value is not True for value in capabilities.values())):
        fail("E_EXTERNAL")
    readonly, writable = profile["readonly"], profile["writable"]
    if type(readonly) is not list or not readonly or type(writable) is not list or len(writable) != 2:
        fail("E_EXTERNAL")
    paths = []
    for item in readonly:
        if type(item) is not dict or set(item) != {"path", "sha256"} or not _hex(item["sha256"], 64):
            fail("E_INPUT")
        paths.append(_absolute(item["path"]))
    for path in writable:
        paths.append(_absolute(path))
    if len(set(paths)) != len(paths):
        fail("E_EXTERNAL")
    for a in paths:
        for b in paths:
            if a != b and b.startswith(a + "/"):
                fail("E_EXTERNAL")
    if not writable[0].endswith("/A") or writable[1] != writable[0][:-1] + "B":
        fail("E_EXTERNAL")
    _exact(profile, expected)
    return _freeze(profile)


ENFORCEMENT = ("monotonic_clock", "memory_cgroup", "pids_cgroup", "disk_quota",
               "workspace_quota", "bounded_log_sink", "output_monitor", "archive_monitor")
CHECKPOINTS = ("before_launch", "running", "cancel_requested", "after_reaping", "before_release")


def resource_checkpoint(observed, enforcement, evidence, checkpoint):
    """Fail-closed fake observation decision; no polling or kernel calls."""
    if (checkpoint not in CHECKPOINTS or type(enforcement) is not dict
            or set(enforcement) != set(ENFORCEMENT)
            or any(value is not True for value in enforcement.values())):
        fail("E_LIMIT")
    check_limits(observed)
    if checkpoint == "before_release" and observed["output_wheels"] != 1:
        fail("E_LIMIT")
    fields = {"inputs_unchanged", "logs_complete", "monitor_alive", "output_quarantined",
              "argv_bound", "environment_bound", "status_known", "children_reaped"}
    if (type(evidence) is not dict or set(evidence) != fields
            or any(value is not True for key, value in evidence.items() if key != "children_reaped")
            or type(evidence["children_reaped"]) is not bool
            or checkpoint in ("after_reaping", "before_release") and not evidence["children_reaped"]):
        fail("E_LIMIT")
    return "CANCEL_AND_QUARANTINE" if checkpoint == "cancel_requested" else "CONTINUE_SYNTHETIC"


def cancellation_decision(snapshot):
    """Symbolic process-group escalation; never signals or waits for children."""
    fields = {"pgid", "owned_pgid", "descendants", "reaped", "grace_elapsed", "cgroup_empty"}
    if type(snapshot) is not dict or set(snapshot) != fields:
        fail("E_FAKE")
    if (any(type(snapshot[key]) is not int or snapshot[key] < 0
            for key in ("pgid", "owned_pgid", "descendants", "reaped"))
            or snapshot["pgid"] < 2 or snapshot["pgid"] != snapshot["owned_pgid"]
            or snapshot["descendants"] > 64 or snapshot["reaped"] > snapshot["descendants"]
            or any(type(snapshot[key]) is not bool for key in ("grace_elapsed", "cgroup_empty"))):
        fail("E_FAKE")
    if snapshot["cgroup_empty"] and snapshot["reaped"] == snapshot["descendants"]:
        return "REAPED_QUARANTINE"
    return "KILL_GROUP_AND_REAP" if snapshot["grace_elapsed"] else "TERM_GROUP_AND_WAIT"


class PinnedRoots:
    """Exclusive no-follow filesystem controls exercised only in invented roots.

    Parent FD must already be trusted, private and exclusively held. No absolute
    path is accepted. Host confinement excluding same-user writers is a required
    external condition; these checks do not create that condition.
    """
    __slots__ = ("_parent", "_anchor", "_entries", "_closed", "_run_id")

    def __init__(self, parent, run_id):
        if type(parent) is not int or not _hex(run_id, 32):
            fail("E_PATH")
        self._parent, self._entries, self._closed, self._run_id = None, [], False, run_id
        try:
            self._parent = os.dup(parent)
            anchor = os.fstat(self._parent)
            _directory(anchor, anchor.st_dev)
            if anchor.st_nlink < 2:
                fail("E_PATH")
            self._anchor = _identity(anchor)[:4]
            run = self._mkdir(self._parent, run_id)
            for branch in ("A", "B"):
                child = self._mkdir(run, branch)
                for leaf in SUBROOTS + ("journal",):
                    self._mkdir(child, leaf)
            # Directory link counts change only while creating known children.
            self._entries = [(p, n, fd, _identity(os.fstat(fd))) for p, n, fd, _ in self._entries]
            self.verify()
        except (OSError, SupervisorError):
            self.close()  # Leave partial/ambiguous objects quarantined, never guess ownership.
            fail("E_PATH")

    def _mkdir(self, parent, name):
        if _identity(os.fstat(self._parent))[:4] != self._anchor:
            fail("E_DRIFT")
        os.mkdir(name, 0o700, dir_fd=parent)  # No exist_ok; collisions always fail.
        descriptor = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
        try:
            info = os.fstat(descriptor)
            _directory(info, self._anchor[0])
            if info.st_nlink != 2 or os.listdir(descriptor):
                fail("E_PATH")
            if _identity(os.stat(name, dir_fd=parent, follow_symlinks=False)) != _identity(info):
                fail("E_DRIFT")
            self._entries.append((parent, name, descriptor, _identity(info)))
            return descriptor
        except (OSError, SupervisorError):
            os.close(descriptor)
            raise

    def verify(self):
        if self._closed:
            fail("E_PATH")
        try:
            if _identity(os.fstat(self._parent))[:4] != self._anchor:
                fail("E_DRIFT")
            for parent, name, descriptor, expected in self._entries:
                current = os.fstat(descriptor)
                _directory(current, self._anchor[0])
                if (_identity(current)[:5] != expected[:5]
                        or _identity(os.stat(name, dir_fd=parent, follow_symlinks=False))[:5] != expected[:5]):
                    fail("E_DRIFT")
                allowed = {n for p, n, _, _ in self._entries if p == descriptor}
                if set(os.listdir(descriptor)) != allowed:
                    fail("E_DRIFT")
            return tuple((name, identity[:5]) for _, name, _, identity in self._entries)
        except OSError:
            fail("E_PATH")

    def cleanup(self, *, children_reaped):
        if children_reaped is not True:
            return "QUARANTINE"
        self.verify()
        try:
            for parent, name, descriptor, expected in reversed(self._entries):
                info = os.fstat(descriptor)
                if (os.listdir(descriptor) or _identity(info)[:4] != expected[:4]
                        or info.st_nlink != 2
                        or _identity(os.stat(name, dir_fd=parent, follow_symlinks=False)) != _identity(info)):
                    fail("E_CLEANUP")
                os.rmdir(name, dir_fd=parent)  # Exact ledger-owned empty leaf only.
            self.close()
            return "CLEANED"
        except OSError:
            fail("E_CLEANUP")

    def close(self):
        if not self._closed:
            for _, _, descriptor, _ in reversed(self._entries):
                os.close(descriptor)
            if self._parent is not None:
                os.close(self._parent)
            self._closed = True


def recover_journal(root, trusted_head):
    """Read-only canonical recovery bound to an externally protected head.

    A trusted head is (chain hash, exact file identity) retained outside the
    writable job. Caller-supplied head is never proof of trusted storage. Any
    pending file, head mismatch or ambiguous publication requires quarantine.
    No automatic replay, head advance or guessed cleanup occurs.
    """
    descriptor = None
    try:
        if type(root) is not int:
            fail("E_ATOMIC")
        info = os.fstat(root)
        _directory(info, info.st_dev)
        if trusted_head is None:
            return "EMPTY" if not os.listdir(root) else "QUARANTINE"
        if (type(trusted_head) is not tuple or len(trusted_head) != 2
                or not _hex(trusted_head[0], 64) or type(trusted_head[1]) is not tuple
                or len(trusted_head[1]) != 9 or os.listdir(root) != ["state.json"]):
            return "QUARANTINE"
        descriptor = os.open("state.json", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=root)
        before = os.fstat(descriptor)
        if (not stat.S_ISREG(before.st_mode) or before.st_nlink != 1
                or before.st_uid != os.getuid() or before.st_dev != info.st_dev
                or stat.S_IMODE(before.st_mode) != 0o600 or before.st_size > 65536
                or _identity(before) != trusted_head[1]):
            return "QUARANTINE"
        raw = os.read(descriptor, 65537)
        rows = json.loads(raw, object_pairs_hook=_pairs,
                          parse_constant=lambda _: fail("E_SCHEMA"))
        if (not rows or raw != canonical(rows) or verify_chain(rows) != trusted_head[0]
                or _identity(os.fstat(descriptor)) != _identity(before)
                or _identity(os.stat("state.json", dir_fd=root, follow_symlinks=False)) != _identity(before)):
            return "QUARANTINE"
        return "RECOVERED_LOCKED"  # Recovery never resumes execution or grants authority.
    except (OSError, ValueError, UnicodeError, RecursionError, SupervisorError):
        return "QUARANTINE"
    finally:
        if descriptor is not None:
            os.close(descriptor)


def append_journal(root, records, trusted_head):
    """Durable journal CAS; returns proposed protected head after file+dir fsync.

    Caller must atomically persist that head in independently protected storage.
    That storage integration is absent, so this helper is not a production
    recovery authorization. A crash before head commit quarantines on recovery.
    """
    expected = "EMPTY" if trusted_head is None else "RECOVERED_LOCKED"
    if recover_journal(root, trusted_head) != expected:
        fail("E_ATOMIC")
    previous = None if trusted_head is None else trusted_head[1]
    identity = persist_synthetic_journal(root, records, previous)
    head = (verify_chain(records), identity)
    if recover_journal(root, head) != "RECOVERED_LOCKED":
        fail("E_ATOMIC")
    return head
