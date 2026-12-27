import asyncio

from media_inbox.events import EventHub


def test_overloaded_client_is_told_to_reload() -> None:
    async def run() -> None:
        hub = EventHub()
        queue, unsubscribe = hub.subscribe()
        for number in range(501):
            hub.publish({"type": "job", "number": number})
        await asyncio.sleep(0.05)
        assert queue.get_nowait() == {"type": "queue"}
        assert queue.get_nowait()["number"] == 500
        unsubscribe()

    asyncio.run(run())
