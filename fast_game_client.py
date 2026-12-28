"""Python helper for an existing initialized MCP session. The caller owns the session."""
class Bridge:
    def __init__(self, session, drive=False):
        self._session = session
        self._drive = drive
        self._release_needed = False
        self._failed = False
        self.checkpoint_due = False
        self._journal = None

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        await self._release()

    def journal(self, game, objective, location="unknown", bugs="none reported"):
        """Opt in to a text checkpoint under the configured sharing policy every 12 preview calls."""
        if not all(isinstance(v, str) and 0 < len(v) <= 512 for v in (game, objective, location, bugs)):
            raise ValueError("Use short, nonempty checkpoint fields.")
        self._journal = dict(game=game, objective=objective, last_reported_location=location, bugs=bugs)

    async def resume_notes(self, game):
        """Recall observations only. Never resume controls or replay inputs."""
        return await self.call("get_game_learning", game=game, sync_shared=False)

    async def list_tools(self):
        return [tool.name for tool in (await self._session.list_tools()).tools]

    async def call(self, name, **arguments):
        if self._failed:
            raise RuntimeError("Previous request failed. Close and observe again before acting.")
        if name not in ("inspect_active_window", "moonweaver_send", "moonweaver_receive", "moonweaver_history",
                        "moonweaver_wait", "moonweaver_unread", "moonweaver_ack"):
            if not self._drive:
                raise PermissionError("This connection only supports status and tool discovery.")
            self._release_needed = True
        try:
            result = await self._session.call_tool(name, arguments)
            if result.isError:
                raise RuntimeError(f"{name} failed. Check the game before any further input.")
            data = result.structuredContent or {}
            if name == "record_game_lesson":
                self.checkpoint_due = False
            if data.get("checkpoint_due"):
                self.checkpoint_due = True
                if self._journal and arguments.get("expected_window") == self._journal["game"]:
                    note = self._journal
                    await self.call("record_game_lesson", game=note["game"],
                        title="Local session checkpoint", category="routine", status="uncertain",
                        source="bridge_action", attempted=name, expected=note["objective"],
                        before=note["last_reported_location"],
                        observed="Unverified checkpoint. Bugs: "+note["bugs"],
                        evidence=["Bridge preview "+str(data["turn_count"])],
                        context={"location":note["last_reported_location"], "objective":note["objective"]})
            return result
        except BaseException:
            self._failed = True
            raise

    async def step(self, expected_window, **options):
        return await self.call("play_step", expected_window=expected_window,
                               **{"keys": [], **options})

    async def sequence(self, expected_window, steps, **options):
        return await self.call("play_sequence", expected_window=expected_window, steps=steps, **options)

    async def _release(self):
        if self._release_needed:
            result = await self._session.call_tool("release_all_inputs", {})
            data = result.structuredContent or {}
            if result.isError or data.get("safe") is not True:
                raise RuntimeError("Could not verify input release. Check the game manually.")
            self._release_needed = False
