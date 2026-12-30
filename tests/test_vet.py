"""The checks before a link is made are best effort, but a failure in one of them must not switch off the others."""
from __future__ import annotations

import pytest

from tests.test_notify_edit import Verdicts
from tests.test_server import V, run
from tests.test_tunnel_manager import fake_cmd
from zinc.config import Settings
from zinc.manager import BlockedError, Manager
from zinc.models import LinkSpec
from zinc.reputation import Reputation
from zinc.store import Store

BAD = "https://bad.example/"


def test_a_scan_that_blows_up_does_not_skip_the_outside_services():
    async def broken_scan(urls):
        raise ValueError("Invalid IPv6 URL")

    async def go():
        s = Settings()
        m = Manager(Store(), fake_cmd, scanner=broken_scan, settings=s, tunnel_timeout=5,
                    reputation=Reputation(s, providers=[Verdicts(s, (BAD,))]))
        try:
            with pytest.raises(BlockedError):
                await m.create(LinkSpec(mode="plain", variants=[V("A", BAD)]), ttl_s=600)
            link = await m.create(LinkSpec(mode="plain", variants=[V("A", BAD)]), ttl_s=600, force=True)
            assert "Invalid IPv6 URL" in m.errors[link.id] and "urlhaus" in link.verdict
        finally:
            await m.shutdown()
    run(go())
