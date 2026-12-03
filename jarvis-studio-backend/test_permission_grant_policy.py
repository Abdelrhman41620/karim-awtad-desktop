"""Permission-grant policy: old blanket grants are void; every dangerous
category (delete / power / computer / screen) still asks every time.

Behavior locked here:
1. Default (KARIM_ASK_ONCE unset): a stored grant never skips a prompt.
2. An old grant file (no policy marker, from an install that shipped
   ask-once-by-default) is void even when the owner opted in afterwards.
3. A policy-2 grant is honored only with KARIM_ASK_ONCE=1 explicitly set.
4. Remote senders always prompt, grant or no grant.
5. Each escalation category asks with its own kind and description.
"""
import json
import unittest
from unittest import mock

import actions
import main


def _grant_file(tmp_path, monkeypatch, data=None):
    p = tmp_path / "permission_grant.json"
    if data is not None:
        p.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(main, "_perm_grant_path", lambda: p)
    return p


def _no_env(monkeypatch):
    monkeypatch.delenv("KARIM_ASK_ONCE", raising=False)


def test_grant_never_counts_by_default(tmp_path, monkeypatch):
    _no_env(monkeypatch)
    _grant_file(tmp_path, monkeypatch,
                {"granted": True, "at": 1, "policy": main._PERM_GRANT_POLICY})
    assert main._permission_granted_once() is False


def test_old_grant_is_void(tmp_path, monkeypatch):
    """A grant from an install with the old default (no policy key) never
    counts, even when the owner later sets KARIM_ASK_ONCE=1."""
    monkeypatch.setenv("KARIM_ASK_ONCE", "1")
    _grant_file(tmp_path, monkeypatch, {"granted": True, "at": 1})
    assert main._permission_granted_once() is False


def test_policy2_grant_counts_when_opted_in(tmp_path, monkeypatch):
    monkeypatch.setenv("KARIM_ASK_ONCE", "1")
    _grant_file(tmp_path, monkeypatch,
                {"granted": True, "at": 1, "policy": main._PERM_GRANT_POLICY})
    assert main._permission_granted_once() is True


def test_remember_writes_policy2(tmp_path, monkeypatch):
    p = _grant_file(tmp_path, monkeypatch)
    main._remember_permission_grant()
    data = json.loads(p.read_text(encoding="utf-8"))
    assert data["granted"] is True and data["policy"] == main._PERM_GRANT_POLICY


class EscalationCategoryPromptTests(unittest.IsolatedAsyncioTestCase):
    """Every escalation category prompts every time by default; a blanket grant
    never covers a remote sender."""

    async def _run(self, *, env: bool, remote: bool, approved: bool):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as td:
            grant = Path(td) / "permission_grant.json"
            grant.write_text(json.dumps(
                {"granted": True, "at": 1, "policy": main._PERM_GRANT_POLICY}),
                encoding="utf-8")
            asked = []

            async def fake_prompt(kind, description, timeout=120.0):
                asked.append((kind, description))
                return approved

            with mock.patch.dict("os.environ",
                                 {"KARIM_ASK_ONCE": "1" if env else "0"}), \
                 mock.patch.object(main, "_perm_grant_path", lambda: grant), \
                 mock.patch.object(main, "is_current_sender_remote",
                                   lambda: remote), \
                 mock.patch.object(main.companion_approvals, "current",
                                   lambda: None), \
                 mock.patch.object(main, "_request_permission_prompt",
                                   fake_prompt):
                out = []
                for kind in ("delete", "power", "computer", "screen"):
                    out.append(await main.request_permission(
                        kind, f"do the {kind} thing"))
            return out, asked

    async def test_remote_senders_always_prompt(self):
        """A blanket grant must never authorize a remote (phone) sender."""
        out, asked = await self._run(env=True, remote=True, approved=False)
        assert out == [False, False, False, False]
        assert [k for k, _ in asked] == ["delete", "power", "computer", "screen"]

    async def test_each_escalation_category_asks_every_time(self):
        """delete / power / computer / screen each prompt by default, and
        approving one kind does not skip the next."""
        out, asked = await self._run(env=False, remote=False, approved=True)
        assert out == [True, True, True, True]
        assert [k for k, _ in asked] == ["delete", "power", "computer", "screen"]

    async def test_opted_in_grant_skips_local_prompts(self):
        """The owner can still opt back into ask-once with KARIM_ASK_ONCE=1."""
        out, asked = await self._run(env=True, remote=False, approved=False)
        assert out == [True, True, True, True] and asked == []


def test_delete_and_power_are_gated_by_local_rules():
    gated, kind, _ = actions.needs_permission({"type": "delete_file", "target": "a.txt"})
    assert gated and kind == "delete"
    gated, kind, _ = actions.needs_permission({"type": "power", "command": "shutdown"})
    assert gated and kind == "power"
    # Benign power stays free — the gate is about irreversible actions only.
    gated, _, _ = actions.needs_permission({"type": "power", "command": "lock"})
    assert gated is False
