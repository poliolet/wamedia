"""Invented inputs only; never invoke a launcher or process-spawning path."""
import importlib.util
import copy
from contextlib import ExitStack
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import traceback
import builtins
import resource
import unittest
from unittest.mock import patch


CANARY_TARGETS = ("subprocess.Popen", "subprocess.run", "subprocess.call",
    "subprocess.check_call", "subprocess.check_output", "socket.socket",
    "os.system", "os.fork", "os.posix_spawn", "os.posix_spawnp",
    "os.execv", "os.execve", "os.execvp", "os.execvpe",
    "os.execl", "os.execle", "os.execlp", "os.execlpe",
    "os.spawnv", "os.spawnve", "os.spawnvp", "os.spawnvpe",
    "os.setsid", "os.setpgid", "os.kill", "os.killpg", "os.wait", "os.waitpid",
    "resource.setrlimit") + tuple("os." + name for name in (
        "unshare", "setns", "pidfd_open", "popen", "spawnl", "spawnle", "spawnlp", "spawnlpe",
        "forkpty", "waitid", "wait3", "wait4") if hasattr(os, name)) + tuple(
        "resource." + name for name in ("prlimit",) if hasattr(resource, name))
_IMPORT = builtins.__import__
def guarded_module_import(name, *args, **kwargs):
    if name.split(".")[0] in {"pip", "setuptools", "Crypto", "Cryptodome", "ctypes"}:
        raise AssertionError("ARTIFACT_OR_NATIVE_IMPORT")
    return _IMPORT(name, *args, **kwargs)

with ExitStack() as import_guards:
    import_guards.enter_context(patch("builtins.__import__", side_effect=guarded_module_import))
    import_canaries = [import_guards.enter_context(patch(name,
        side_effect=AssertionError("FORBIDDEN_IMPORT_CALL"))) for name in CANARY_TARGETS]
    SPEC = importlib.util.spec_from_file_location(
        "synthetic_supervisor", Path(__file__).resolve().parents[1] /
        "tools/pre_s2a7_build_supervisor.py")
    supervisor = importlib.util.module_from_spec(SPEC)
    SPEC.loader.exec_module(supervisor)
    for canary in import_canaries:
        canary.assert_not_called()


class SupervisorTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        # Every new supervisor test is denied all real process/network entrypoints.
        self.canaries = []
        for target in CANARY_TARGETS:
            self.canaries.append(self.stack.enter_context(patch(target, side_effect=AssertionError("FORBIDDEN_CALL"))))
        self.canaries.append(self.stack.enter_context(patch.object(
            supervisor.RealProcessAdapter, "spawn", side_effect=AssertionError("REAL_ADAPTER"))))
        original_import = builtins.__import__
        def guarded_import(name, *args, **kwargs):
            if name.split(".")[0] in {"pip", "setuptools", "Crypto", "Cryptodome"}:
                raise AssertionError("ARTIFACT_IMPORT")
            return original_import(name, *args, **kwargs)
        self.stack.enter_context(patch("builtins.__import__", side_effect=guarded_import))
        self.addCleanup(self.assert_no_real_calls)
        self.doc = {
            "schema_version": 1, "baseline_commit": "a" * 40,
            "residual_policy_commit": "b" * 40, "plan_sha256": "c" * 64,
            "execution_authorized": False, "build_authorized": False,
            "bindings": {key: {"invented": key} for key in supervisor.BINDINGS},
            "commands": [dict(stage=stage, argv=["${UNRESOLVED}", "literal;$(never)"], status="not_run")
                         for stage in supervisor.STAGES],
            "environment": dict(HOME="${RUN_HOME}", TMPDIR="${RUN_TMP}", LANG="C",
                LC_ALL="C", TZ="UTC", PIP_CONFIG_FILE="/dev/null", SETUPTOOLS_USE_DISTUTILS="local"),
            "limits": dict(supervisor.LIMITS),
            "contracts": {"external_preconditions": list(supervisor.EXTERNAL)},
        }

    def assert_no_real_calls(self):
        for canary in self.canaries:
            canary.assert_not_called()
        self.assertEqual(supervisor.RealProcessAdapter.calls, 0)

    def validate(self, doc=None, expected=None):
        doc = self.doc if doc is None else doc
        raw = supervisor.canonical(doc)
        return supervisor.validate_lock(raw, supervisor.sha256(raw), self.doc if expected is None else expected)

    def assert_code(self, code, function):
        with self.assertRaises(supervisor.SupervisorError) as error:
            function()
        self.assertEqual(str(error.exception), code)

    def test_execution_gate_is_unconditional(self):
        public = supervisor.Supervisor()
        for stage in supervisor.STATES + ("execute", "build", "--force", None):
            for overrides in ({}, {"execution_authorized": True}, {"build_authorized": True},
                              {"config": {"execution_authorized": True}}):
                with patch.dict(os.environ, {"EXECUTION_AUTHORIZED": "1", "BUILD_AUTHORIZED": "true"}):
                    self.assert_code("E_GATE", lambda: public.request(stage, **overrides))
        for field in ("execution_authorized", "build_authorized"):
            with self.assertRaises(AttributeError):
                setattr(public, field, True)
            self.assertIs(getattr(public, field), False)
            changed = copy.deepcopy(self.doc)
            changed[field] = True
            self.assert_code("E_GATE", lambda: self.validate(changed, changed))

    def test_lock_schema_hash_immutability_and_determinism(self):
        locked = self.validate()
        self.assertEqual(locked["commands"][0]["argv"], ("${UNRESOLVED}", "literal;$(never)"))
        with self.assertRaises(TypeError):
            locked["commands"][0]["argv"][0] = "override"
        raw = supervisor.canonical(self.doc)
        self.assertEqual(raw, supervisor.canonical(json.loads(raw)))
        self.assert_code("E_HASH", lambda: supervisor.validate_lock(raw, "0" * 64, self.doc))
        for malformed in (b"{", b'[]', b'{"schema_version":1,"schema_version":1}', b'NaN',
                          b"[" * 2000 + b"]" * 2000):
            self.assert_code("E_SCHEMA", lambda: supervisor.validate_lock(malformed, supervisor.sha256(malformed), self.doc))
        for key, value in (("schema_version", True), ("unexpected", "invented"),
                           ("commands", []), ("bindings", []), ("limits", [])):
            changed = copy.deepcopy(self.doc)
            changed[key] = value
            self.assert_code("E_SCHEMA", lambda: self.validate(changed, changed))

    def test_every_bound_class_and_external_assertion_drift_rejects(self):
        for field in ("baseline_commit", "plan_sha256", "residual_policy_commit"):
            changed = copy.deepcopy(self.doc)
            changed[field] = "d" * len(changed[field])
            self.assert_code("E_DRIFT", lambda: self.validate(changed))
        for kind in supervisor.BINDINGS:
            changed = copy.deepcopy(self.doc)
            changed["bindings"][kind]["new_observation"] = "drift"
            self.assert_code("E_DRIFT", lambda: self.validate(changed))
        for kind, fields in {"toolchain": ("path", "sha256", "resolved_target"),
                "interpreter": ("version", "header_sha256", "config", "resolved_target"),
                "environment": ("allowlist", "host"), "profile": ("network_denied", "profile_hash")}.items():
            expected = copy.deepcopy(self.doc)
            expected["bindings"][kind] = {key: "original" for key in fields}
            for field in fields:
                changed = copy.deepcopy(expected)
                changed["bindings"][kind][field] = "drift"
                self.assert_code("E_DRIFT", lambda: self.validate(changed, expected))
        public = supervisor.Supervisor()
        raw = supervisor.canonical(self.doc)
        assertions = dict.fromkeys(supervisor.EXTERNAL, True)
        self.assertEqual(public.validate(raw, supervisor.sha256(raw), self.doc,
            self.doc["bindings"], assertions)[1], "LOCKED")
        for key in assertions:
            changed = dict(assertions, **{key: False})
            self.assert_code("E_EXTERNAL", lambda: public.validate(raw, supervisor.sha256(raw),
                self.doc, self.doc["bindings"], changed))
        changed = copy.deepcopy(self.doc["bindings"])
        changed["interpreter"]["header_config_resolved_path"] = "drift"
        self.assert_code("E_DRIFT", lambda: public.validate(raw, supervisor.sha256(raw),
            self.doc, changed, assertions))

    def test_environment_and_limits_are_exact(self):
        expected = self.doc["environment"]
        for key in ("PYTHONPATH", "LD_PRELOAD", "HTTP_PROXY", "PIP_INDEX_URL", "PATH", "CFLAGS",
                    "AWS_SECRET_ACCESS_KEY", "HOME", "LC_ALL", "CC"):
            changed = dict(expected, **{key: "SYNTHETIC_OVERRIDE"})
            self.assert_code("E_ENV", lambda: supervisor.check_environment(changed, expected))
        supervisor.check_limits(dict(supervisor.LIMITS))
        supervisor.check_limits(dict.fromkeys(supervisor.LIMITS, 0))
        for key, maximum in supervisor.LIMITS.items():
            for value in (-1, maximum + 1, True):
                self.assert_code("E_LIMIT", lambda: supervisor.check_limits(dict(supervisor.LIMITS, **{key: value})))
        self.assert_code("E_LIMIT", lambda: supervisor.check_limits({}))

    def test_nofollow_synthetic_inputs_and_drift(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            nested = root / "nested"
            nested.mkdir(mode=0o700)
            path = nested / "input.bin"
            content = b"SYNTHETIC_INPUT"
            path.write_bytes(content)
            path.chmod(0o400)
            descriptor = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            self.addCleanup(os.close, descriptor)
            expected = supervisor.sha256(content)
            result = supervisor.inspect_input(descriptor, "nested/input.bin", expected, len(content))
            self.assertEqual(result[-2:], (expected, len(content)))
            for bad in ("../input.bin", "/input.bin", "nested//input.bin", "nested/./input.bin", "", "x\x00", "x\\y"):
                self.assert_code("E_PATH", lambda: supervisor.inspect_input(descriptor, bad, expected, 100))
            self.assert_code("E_DRIFT", lambda: supervisor.inspect_input(descriptor, "nested/input.bin", "0" * 64, 100))
            self.assert_code("E_INPUT", lambda: supervisor.inspect_input(descriptor, "nested/input.bin", expected, 1))
            link = root / "alias"
            link.symlink_to("nested")
            self.assert_code("E_PATH", lambda: supervisor.inspect_input(descriptor, "alias/input.bin", expected, 100))
            (root / "leaf").symlink_to("nested/input.bin")
            self.assert_code("E_PATH", lambda: supervisor.inspect_input(descriptor, "leaf", expected, 100))
            os.link(path, nested / "hardlink")
            self.assert_code("E_INPUT", lambda: supervisor.inspect_input(descriptor, "nested/input.bin", expected, 100))
            (nested / "hardlink").unlink()
            path.chmod(0o600)
            self.assert_code("E_INPUT", lambda: supervisor.inspect_input(descriptor, "nested/input.bin", expected, 100))
            path.chmod(0o400)
            nested.chmod(0o755)
            self.assert_code("E_PATH", lambda: supervisor.inspect_input(descriptor, "nested/input.bin", expected, 100))
            nested.chmod(0o700)
            os.mkfifo(root / "fifo", 0o600)
            self.assert_code("E_INPUT", lambda: supervisor.inspect_input(descriptor, "fifo", expected, 100))
            # Simulate an ancestor replacement after opening, with invented data.
            # Device/owner observations are injected, never mount/chown operations.
            info = os.fstat(descriptor)
            for field in ("st_dev", "st_uid"):
                fake = type("SyntheticStat", (), {name: getattr(info, name) for name in
                    ("st_mode", "st_uid", "st_dev")})()
                setattr(fake, field, getattr(info, field) + 1)
                self.assert_code("E_PATH", lambda: supervisor._directory(fake, info.st_dev))
            before_stat = os.stat
            with patch.object(supervisor.os, "stat", side_effect=lambda *a, **kw: before_stat(root, follow_symlinks=False)):
                self.assert_code("E_DRIFT", lambda: supervisor.inspect_input(descriptor, "nested/input.bin", expected, 100))

    def test_empty_roots_ab_separation_and_owned_cleanup(self):
        roots = supervisor.plan_roots("a" * 32)
        self.assertEqual(len(roots), 18)
        self.assertEqual(len(set(roots)), 18)
        self.assertTrue(all("/A/" in p for p in roots[:9]))
        self.assertTrue(all("/B/" in p for p in roots[9:]))
        self.assert_code("E_PATH", lambda: supervisor.plan_roots("../bad"))
        with tempfile.TemporaryDirectory() as temp:
            descriptor = os.open(temp, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                identity = supervisor.inspect_empty_root(descriptor)
                owned = supervisor.plan_roots("a" * 32)[0]
                ledger = {owned: identity}
                self.assertEqual(supervisor.cleanup_decision(ledger, ledger, children_reaped=True), (owned,))
                self.assertEqual(supervisor.cleanup_decision(ledger, ledger, children_reaped=False), "QUARANTINE")
                self.assertEqual(supervisor.cleanup_decision(ledger, {}, children_reaped=True), "QUARANTINE")
                aliases = dict(ledger, **{supervisor.plan_roots("a" * 32)[9]: identity})
                self.assertEqual(supervisor.cleanup_decision(aliases, aliases, children_reaped=True), "QUARANTINE")
                (Path(temp) / "foreign").write_bytes(b"SYNTHETIC_FOREIGN")
                self.assert_code("E_PATH", lambda: supervisor.inspect_empty_root(descriptor))
            finally:
                os.close(descriptor)

    def test_fake_monotonic_atomic_hashchain_and_quarantine(self):
        fake, journal = supervisor.SyntheticProcessAdapter(), supervisor.SyntheticJournal()
        model = supervisor.SyntheticLifecycle(fake, journal)
        self.assert_code("E_STATE", lambda: model.advance("ROOTS_PREPARED", verified=True))
        self.assert_code("E_STATE", lambda: model.advance("PREFLIGHT_VERIFIED", verified=False))
        old = journal.records
        self.assert_code("E_ATOMIC", lambda: model.advance("PREFLIGHT_VERIFIED", verified=True, fail_before_commit=True))
        self.assertEqual(journal.records, old)
        for state in supervisor.STATES[1:6]:
            model.advance(state, verified=True)
            self.assert_code("E_STATE", lambda: model.advance(state, verified=True))
        self.assert_code("E_STATE", lambda: model.advance("CHILDREN_REAPED", verified=True))
        fake.cancel_and_reap()
        self.assertEqual(fake.children, 0)
        self.assertEqual(fake.events, ["terminate_group", "grace_deadline", "kill_group", "reap_all"])
        for state in supervisor.STATES[6:]:
            model.advance(state, verified=True)
        supervisor.verify_chain(journal.records)
        self.assert_code("E_ATOMIC", lambda: journal.append("0" * 64, {}))
        tampered = [dict(row) for row in journal.records]
        tampered[1]["state"] = "TOOLS_PROVISIONED"
        self.assert_code("E_CHAIN", lambda: supervisor.verify_chain(tampered))
        self.assert_code("E_FAKE", lambda: supervisor.SyntheticLifecycle(supervisor.RealProcessAdapter(), supervisor.SyntheticJournal()))

    def test_finite_redacted_errors_and_no_executable_surface(self):
        self.assertEqual(str(supervisor.SupervisorError("SYNTHETIC_SECRET /invented/private")), "E_SCHEMA")
        for value in (None, [], {}):
            self.assertEqual(str(supervisor.SupervisorError(value)), "E_SCHEMA")
        self.assertFalse(hasattr(supervisor, "main"))
        self.assertFalse(hasattr(supervisor, "subprocess"))
        self.assertFalse(hasattr(supervisor, "socket"))
        self.assertEqual(set(supervisor.ERRORS), {str(supervisor.SupervisorError(code)) for code in supervisor.ERRORS})

    def test_cancellation_is_terminal(self):
        model = supervisor.SyntheticLifecycle(supervisor.SyntheticProcessAdapter(), supervisor.SyntheticJournal())
        model.cancel()
        self.assert_code("E_STATE", lambda: model.advance("PREFLIGHT_VERIFIED", verified=True))

    def test_cleanup_hardlink_and_unowned_root_rejects(self):
        identity = (1, 2, os.getuid(), 0o400, 2, 1, 1, 1, "regular")
        ledger = {"foreign/file": identity}
        self.assertEqual(supervisor.cleanup_decision(ledger, ledger, children_reaped=True), "QUARANTINE")
        owned = supervisor.plan_roots("a" * 32)[0] + "/file"
        ledger = {owned: identity}
        self.assertEqual(supervisor.cleanup_decision(ledger, ledger, children_reaped=True), "QUARANTINE")
        valid = list(identity)
        valid[4] = 1
        ledger = {owned: tuple(valid)}
        self.assertEqual(supervisor.cleanup_decision(ledger, ledger, children_reaped=True), (owned,))
        for index, value in ((2, os.getuid() + 1), (3, 0o644), (8, "socket")):
            invalid = list(valid)
            invalid[index] = value
            ledger = {owned: tuple(invalid)}
            self.assertEqual(supervisor.cleanup_decision(ledger, ledger, children_reaped=True), "QUARANTINE")

    def test_invalid_helper_types_are_finite(self):
        for action in (lambda: supervisor.check_limits(None),
                       lambda: supervisor.cleanup_decision([], [], children_reaped=True),
                       lambda: supervisor.verify_chain([None])):
            with self.assertRaises(supervisor.SupervisorError):
                action()

    def test_resource_override_and_incomplete_reaping_reject(self):
        ceilings = dict(supervisor.LIMITS, memory_bytes=2 ** 50)
        self.assert_code("E_LIMIT", lambda: supervisor.check_limits(dict(supervisor.LIMITS), ceilings))
        fake = supervisor.SyntheticProcessAdapter(2)
        model = supervisor.SyntheticLifecycle(fake, supervisor.SyntheticJournal())
        model.cancel(remaining=1)
        self.assertEqual(fake.children, 1)
        self.assertTrue(model.cancelled)
        self.assert_code("E_STATE", lambda: model.advance("PREFLIGHT_VERIFIED", verified=True))

    def test_evidence_bound_to_journal(self):
        journal = supervisor.SyntheticJournal()
        model = supervisor.SyntheticLifecycle(supervisor.SyntheticProcessAdapter(), journal)
        evidence = {"command": ["invented"], "environment": {"LANG": "C"},
                    "input": "a" * 64, "resource": 1, "status": "not_run"}
        model.advance("PREFLIGHT_VERIFIED", verified=True, evidence=evidence)
        self.assertEqual(journal.records[-1]["evidence_sha256"], supervisor.sha256(supervisor.canonical(evidence)))
        rows = [dict(row) for row in journal.records]
        rows[-1]["evidence_sha256"] = "0" * 64
        self.assert_code("E_CHAIN", lambda: supervisor.verify_chain(rows))

    def test_fake_dispatch_and_error_context_are_closed(self):
        fake = supervisor.SyntheticProcessAdapter()
        with self.assertRaises(AttributeError):
            fake.cancel_and_reap = lambda: self.fail("injected")
        with tempfile.TemporaryDirectory() as temp:
            root = os.open(temp, os.O_RDONLY | os.O_DIRECTORY)
            try:
                try:
                    supervisor.inspect_input(root, "SYNTHETIC_PRIVATE_LEAF", "0" * 64, 20)
                except supervisor.SupervisorError as error:
                    self.assertTrue(error.__suppress_context__)
                    self.assertNotIn("FileNotFoundError", "".join(traceback.format_exception(error)))
                    self.assertEqual(str(error), "E_PATH")
            finally:
                os.close(root)

    def test_synthetic_journal_atomic_persistence_and_replay(self):
        journal = supervisor.SyntheticJournal()
        model = supervisor.SyntheticLifecycle(supervisor.SyntheticProcessAdapter(), journal)
        with tempfile.TemporaryDirectory() as temp:
            root = os.open(temp, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                identity = supervisor.persist_synthetic_journal(root, journal.records)
                path = Path(temp) / "state.json"
                old = path.read_bytes()
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
                model.advance("PREFLIGHT_VERIFIED", verified=True)
                self.assert_code("E_ATOMIC", lambda: supervisor.persist_synthetic_journal(
                    root, journal.records, identity, fail_before_commit=True))
                self.assertEqual(path.read_bytes(), old)
                self.assertEqual(os.listdir(root), ["state.json"])
                identity = supervisor.persist_synthetic_journal(root, journal.records, identity)
                supervisor.verify_chain(json.loads(path.read_bytes()))
                self.assert_code("E_CHAIN", lambda: supervisor.persist_synthetic_journal(root, journal.records, identity))
                os.link(path, Path(temp) / "hardlink")
                self.assert_code("E_ATOMIC", lambda: supervisor.persist_synthetic_journal(root, journal.records, identity))
            finally:
                os.close(root)

    def test_journal_replacement_and_io_failure_quarantine(self):
        journal = supervisor.SyntheticJournal()
        supervisor.SyntheticLifecycle(supervisor.SyntheticProcessAdapter(), journal)
        with tempfile.TemporaryDirectory() as temp:
            root = os.open(temp, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            original_fsync = os.fsync
            def substitute(descriptor):
                original_fsync(descriptor)
                pending = Path(temp) / ".pending"
                if pending.exists():
                    pending.rename(Path(temp) / "displaced")
                    pending.symlink_to("displaced")
            try:
                with patch.object(supervisor.os, "fsync", side_effect=substitute):
                    self.assert_code("E_ATOMIC", lambda: supervisor.persist_synthetic_journal(root, journal.records))
                self.assertFalse((Path(temp) / "state.json").exists())
                self.assertTrue((Path(temp) / ".pending").is_symlink())
            finally:
                os.close(root)
        for mutation in ("mode", "bytes"):
            with tempfile.TemporaryDirectory() as temp:
                root = os.open(temp, os.O_RDONLY | os.O_DIRECTORY)
                original_fsync = os.fsync
                def alter_published(descriptor):
                    original_fsync(descriptor)
                    if descriptor == root:
                        path = Path(temp) / "state.json"
                        if mutation == "mode":
                            path.chmod(0o644)
                        else:
                            path.write_bytes(b"x" * path.stat().st_size)
                try:
                    with patch.object(supervisor.os, "fsync", side_effect=alter_published):
                        self.assert_code("E_ATOMIC", lambda: supervisor.persist_synthetic_journal(root, journal.records))
                    self.assertTrue((Path(temp) / "state.json").exists())
                finally:
                    os.close(root)
        with tempfile.TemporaryDirectory() as temp:
            root = os.open(temp, os.O_RDONLY | os.O_DIRECTORY)
            try:
                with patch.object(supervisor.os, "fsync", side_effect=OSError("SYNTHETIC_IO")):
                    self.assert_code("E_ATOMIC", lambda: supervisor.persist_synthetic_journal(root, journal.records))
                self.assertEqual(os.listdir(root), [])
                identity = supervisor.persist_synthetic_journal(root, journal.records)
                before = (Path(temp) / "state.json").read_bytes()
                model = supervisor.SyntheticLifecycle(supervisor.SyntheticProcessAdapter(), supervisor.SyntheticJournal())
                model.advance("PREFLIGHT_VERIFIED", verified=True)
                with patch.object(supervisor.os, "replace", side_effect=OSError("SYNTHETIC_IO")):
                    self.assert_code("E_ATOMIC", lambda: supervisor.persist_synthetic_journal(root, model.journal.records, identity))
                self.assertEqual((Path(temp) / "state.json").read_bytes(), before)
                self.assertEqual(os.listdir(root), ["state.json"])
            finally:
                os.close(root)

    def test_four_immutable_gates_and_substituted_preparation(self):
        doc = dict(schema_version=1, baseline_commit="a" * 40, prior_lock_sha256="b" * 64,
                   bindings={"invented": "c" * 64}, **dict.fromkeys(supervisor.GATES, False))
        raw = supervisor.canonical(doc)
        supervisor.validate_preparation(raw, supervisor.sha256(raw), doc)
        for field in supervisor.GATES:
            for public in (supervisor.Supervisor(), supervisor.ActivationAdapter()):
                self.assertIs(getattr(public, field), False)
                with self.assertRaises(AttributeError):
                    setattr(public, field, True)
            for value in (True, 1, "false", None):
                changed = dict(doc, **{field: value})
                altered = supervisor.canonical(changed)
                self.assert_code("E_GATE", lambda: supervisor.validate_preparation(altered,
                    supervisor.sha256(altered), changed))
        adapter = supervisor.ActivationAdapter()
        for method in (adapter.activate, adapter.launch, adapter.terminate, adapter.reap):
            with patch.dict(os.environ, dict.fromkeys((key.upper() for key in supervisor.GATES), "true")):
                self.assert_code("E_GATE", lambda: method(doc, adapter=object(), config=dict.fromkeys(supervisor.GATES, True)))
        for field in ("baseline_commit", "prior_lock_sha256", "bindings"):
            changed = dict(doc, **{field: "c" * 40 if field == "baseline_commit" else
                                   "d" * 64 if field == "prior_lock_sha256" else {"new": "invented"}})
            altered = supervisor.canonical(changed)
            self.assert_code("E_DRIFT", lambda: supervisor.validate_preparation(altered, supervisor.sha256(altered), doc))
        self.assert_code("E_DRIFT", lambda: supervisor.validate_preparation(raw + b"\n", supervisor.sha256(raw + b"\n"), doc))

    def launch_contract(self):
        environment = dict(HOME="/invented/A/home", TMPDIR="/invented/A/tmp", LANG="C",
            LC_ALL="C", TZ="UTC", PIP_CONFIG_FILE="/dev/null", SOURCE_DATE_EPOCH="1",
            SETUPTOOLS_USE_DISTUTILS="local", CC="/invented/bin/cc", AR="/invented/bin/ar",
            LDSHARED="/invented/bin/cc -shared")
        return dict(argv=["/invented/bin/python", "-I", "-S", "-B", "/invented/child.py",
                         "build_wheel", "--backend", "setuptools.build_meta", "--target", "/invented/tools",
                         "--source-fd", "4", "--output-fd", "6"],
            executable_sha256="a" * 64, launcher_sha256="b" * 64, backend_sha256="c" * 64,
            input_sha256="d" * 64, environment=environment, cwd="/invented/A/source",
            cwd_identity=[1, 2, 3], source_identity=[1, 4, 3], pass_fds=[3, 4, 5, 6, 7, 8],
            fd_roles=dict(cwd=3, source=4, tools=5, output=6, stdout=7, stderr=8),
            stdin="closed", log_mode=0o600, umask=0o077, new_session=True,
            parent_death="kill_and_subreaper", descendants="cgroup_empty_and_waitpid_complete",
            backend="setuptools.build_meta", backend_target="/invented/tools", status="not_run")

    def test_closed_child_launch_contract_has_no_execution_surface(self):
        contract = self.launch_contract()
        validated = supervisor.validate_launch(contract, contract)
        self.assertIsInstance(validated["argv"], tuple)
        for key, value in (("argv", "shell string"), ("argv", ["python"]), ("stdin", "inherit"),
                ("pass_fds", [0, 1, 2]), ("umask", 0), ("log_mode", 0o644),
                ("new_session", False), ("parent_death", "none"), ("descendants", "leader_only"),
                ("backend", "arbitrary.backend"), ("status", "run"), ("shell", True),
                ("cwd", "/invented/../escape"), ("backend_target", "${TARGET}")):
            changed = dict(contract, **{key: value})
            with self.assertRaises(supervisor.SupervisorError):
                supervisor.validate_launch(changed, changed)
        for index, value in ((0, "python"), (4, "${LAUNCHER}"), (5, "arbitrary_hook"), (1, "-c")):
            changed = copy.deepcopy(contract)
            changed["argv"][index] = value
            with self.assertRaises(supervisor.SupervisorError):
                supervisor.validate_launch(changed, changed)
        for field in ("executable_sha256", "launcher_sha256", "backend_sha256", "input_sha256"):
            changed = dict(contract, **{field: "f" * 64})
            self.assert_code("E_DRIFT", lambda: supervisor.validate_launch(changed, contract))
        for key in contract["environment"]:
            changed = copy.deepcopy(contract)
            del changed["environment"][key]
            self.assert_code("E_ENV", lambda: supervisor.validate_launch(changed, changed))
        changed = copy.deepcopy(contract)
        changed["environment"]["PATH"] = "/invented/bin"
        self.assert_code("E_ENV", lambda: supervisor.validate_launch(changed, changed))
        changed = copy.deepcopy(contract)
        changed["fd_roles"]["source"] = 3
        self.assert_code("E_INPUT", lambda: supervisor.validate_launch(changed, changed))

    def test_concrete_confinement_contract_requires_every_capability(self):
        profile = dict(mechanism="/invented/bin/reviewed-sandbox", mechanism_sha256="a" * 64,
            readonly=[dict(path="/invented/input", sha256="b" * 64)],
            writable=["/invented/run/A", "/invented/run/B"], denied=list(supervisor.CONFINEMENT_DENIALS),
            socket_families=[], capabilities=list(supervisor.CONFINEMENT_CAPABILITIES),
            activation_authorized=False, status="not_run")
        capabilities = dict.fromkeys(supervisor.CONFINEMENT_CAPABILITIES, True)
        supervisor.validate_confinement(profile, profile, capabilities)
        for key in capabilities:
            self.assert_code("E_EXTERNAL", lambda: supervisor.validate_confinement(profile, profile,
                dict(capabilities, **{key: False})))
        for key, value in (("activation_authorized", True), ("socket_families", [2]),
                           ("denied", []), ("writable", ["/invented/run/A", "/invented/run/A/B"]),
                           ("readonly", [dict(path="/invented", sha256="b" * 64)]),
                           ("mechanism", "${UNRESOLVED}")):
            changed = dict(profile, **{key: value})
            with self.assertRaises(supervisor.SupervisorError):
                supervisor.validate_confinement(changed, changed, capabilities)

    def test_exclusive_pinned_roots_separation_cleanup_and_substitution(self):
        with tempfile.TemporaryDirectory() as temp:
            fd = os.open(temp, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                roots = supervisor.PinnedRoots(fd, "a" * 32)
                self.addCleanup(roots.close)
                ledger = roots.verify()
                self.assertEqual(len(ledger), 23)
                self.assertEqual(len({identity[:2] for _, identity in ledger}), 23)
                self.assert_code("E_PATH", lambda: supervisor.PinnedRoots(fd, "a" * 32))
                self.assertEqual(roots.cleanup(children_reaped=False), "QUARANTINE")
                self.assertEqual(roots.cleanup(children_reaped=True), "CLEANED")
                self.assertEqual(os.listdir(fd), [])
                roots = supervisor.PinnedRoots(fd, "b" * 32)
                self.addCleanup(roots.close)
                branch = Path(temp) / ("b" * 32) / "A"
                branch.rename(branch.with_name("displaced"))
                branch.symlink_to("displaced")
                self.assert_code("E_DRIFT", roots.verify)
                self.assert_code("E_DRIFT", lambda: roots.cleanup(children_reaped=True))
                self.assertTrue(branch.is_symlink())
            finally:
                os.close(fd)

    def test_pinned_roots_foreign_modes_and_creation_interruption(self):
        for mutation in ("foreign", "mode"):
            with tempfile.TemporaryDirectory() as temp:
                fd = os.open(temp, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    roots = supervisor.PinnedRoots(fd, "c" * 32)
                    leaf = Path(temp) / ("c" * 32) / "A" / "cache"
                    if mutation == "foreign":
                        (leaf / "foreign").write_bytes(b"INVENTED")
                    else:
                        leaf.chmod(0o755)
                    with self.assertRaises(supervisor.SupervisorError):
                        roots.cleanup(children_reaped=True)
                    roots.close()
                    self.assertTrue(leaf.exists())
                finally:
                    os.close(fd)
        with tempfile.TemporaryDirectory() as temp:
            fd = os.open(temp, os.O_RDONLY | os.O_DIRECTORY)
            real_mkdir = os.mkdir
            def interrupted(name, *args, **kwargs):
                if name == "B":
                    raise OSError("INVENTED_PRIVATE")
                return real_mkdir(name, *args, **kwargs)
            try:
                with patch.object(supervisor.os, "mkdir", side_effect=interrupted):
                    self.assert_code("E_PATH", lambda: supervisor.PinnedRoots(fd, "d" * 32))
                self.assertTrue((Path(temp) / ("d" * 32) / "A").exists())
            finally:
                os.close(fd)

    def test_durable_recovery_requires_protected_head_and_canonical_bytes(self):
        model = supervisor.SyntheticLifecycle(supervisor.SyntheticProcessAdapter(), supervisor.SyntheticJournal())
        with tempfile.TemporaryDirectory() as temp:
            fd = os.open(temp, os.O_RDONLY | os.O_DIRECTORY)
            try:
                self.assertEqual(supervisor.recover_journal(fd, None), "EMPTY")
                with patch.object(supervisor.os, "fsync", wraps=os.fsync) as synced:
                    head = supervisor.append_journal(fd, model.journal.records, None)
                    self.assertEqual(synced.call_args_list[-1].args, (fd,))
                    self.assertGreaterEqual(synced.call_count, 2)
                self.assertEqual(supervisor.recover_journal(fd, head), "RECOVERED_LOCKED")
                self.assertEqual(supervisor.recover_journal(fd, None), "QUARANTINE")
                self.assertEqual(supervisor.recover_journal(fd, ("f" * 64, head[1])), "QUARANTINE")
                self.assert_code("E_CHAIN", lambda: supervisor.append_journal(fd, model.journal.records, head))
                model.advance("PREFLIGHT_VERIFIED", verified=True)
                new_head = supervisor.append_journal(fd, model.journal.records, head)
                self.assertEqual(supervisor.recover_journal(fd, head), "QUARANTINE")
                self.assertEqual(supervisor.recover_journal(fd, new_head), "RECOVERED_LOCKED")
                (Path(temp) / ".pending").write_bytes(b"INVENTED_INTERRUPTION")
                self.assertEqual(supervisor.recover_journal(fd, new_head), "QUARANTINE")
                (Path(temp) / ".pending").unlink()
                path = Path(temp) / "state.json"
                path.write_bytes(path.read_bytes() + b" ")
                changed_head = (new_head[0], supervisor._identity(path.stat()))
                self.assertEqual(supervisor.recover_journal(fd, changed_head), "QUARANTINE")
            finally:
                os.close(fd)

    def test_resource_monitor_loss_and_fake_process_group_escalation(self):
        enforcement = dict.fromkeys(supervisor.ENFORCEMENT, True)
        evidence = dict.fromkeys(("inputs_unchanged", "logs_complete", "monitor_alive", "output_quarantined",
            "argv_bound", "environment_bound", "status_known", "children_reaped"), True)
        for checkpoint in supervisor.CHECKPOINTS:
            supervisor.resource_checkpoint(dict(supervisor.LIMITS), enforcement, evidence, checkpoint)
        for key in enforcement:
            self.assert_code("E_LIMIT", lambda: supervisor.resource_checkpoint(dict(supervisor.LIMITS),
                dict(enforcement, **{key: False}), evidence, "running"))
        for key in evidence:
            self.assert_code("E_LIMIT", lambda: supervisor.resource_checkpoint(dict(supervisor.LIMITS),
                enforcement, dict(evidence, **{key: False}), "before_release"))
        for key, value in supervisor.LIMITS.items():
            self.assert_code("E_LIMIT", lambda: supervisor.resource_checkpoint(dict(supervisor.LIMITS, **{key: value + 1}),
                enforcement, evidence, "running"))
        state = dict(pgid=42, owned_pgid=42, descendants=2, reaped=0, grace_elapsed=False, cgroup_empty=False)
        self.assertEqual(supervisor.cancellation_decision(state), "TERM_GROUP_AND_WAIT")
        state["grace_elapsed"] = True
        self.assertEqual(supervisor.cancellation_decision(state), "KILL_GROUP_AND_REAP")
        state.update(reaped=2, cgroup_empty=True)
        self.assertEqual(supervisor.cancellation_decision(state), "REAPED_QUARANTINE")
        self.assert_code("E_FAKE", lambda: supervisor.cancellation_decision(dict(state, pgid=1)))

    def test_review_regressions_exact_output_and_bound_compiler_flags(self):
        evidence = dict.fromkeys(("inputs_unchanged", "logs_complete", "monitor_alive", "output_quarantined",
            "argv_bound", "environment_bound", "status_known", "children_reaped"), True)
        self.assert_code("E_LIMIT", lambda: supervisor.resource_checkpoint(
            dict(supervisor.LIMITS, output_wheels=0), dict.fromkeys(supervisor.ENFORCEMENT, True),
            evidence, "before_release"))
        contract = self.launch_contract()
        contract["environment"]["CC"] = "/invented/bin/cc -pthread"
        contract["environment"]["LDSHARED"] = (
            "/invented/bin/cc -pthread -shared -Wl,-z,noexecstack -Wl,-z,relro "
            "-Wl,-z,now -Wl,--build-id=sha1 -Wl,--exclude-libs,ALL")
        supervisor.validate_launch(contract, contract)
