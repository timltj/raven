"""The calls that the bot can make. See `raven_interface/work.py`."""

from collections.abc import AsyncIterator

from pydantic import TypeAdapter, ValidationError
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import Request
from starlette.responses import Response, StreamingResponse
from starlette.routing import Route

from raven_agent.conversation import Conversation
from raven_agent.jobs import Job, Jobs
from raven_agent.preferences import Preferences, WrongChoiceError
from raven_agent.side_sessions.work import SideWork
from raven_agent.storage.attachments import Attachments
from raven_agent.storage.memory import MemoryFolder
from raven_interface.attachments import FileGiven
from raven_interface.work import HOST, WORK, Answer, Known, Settings, WorkId

ID: TypeAdapter[str] = TypeAdapter(WorkId)
FILE = "/files/{chat:int}/{message:int}"


def make_app(
    jobs: Jobs,
    conversation: Conversation,
    side_work: SideWork,
    chosen: Preferences,
    memory: MemoryFolder,
    attachments: Attachments,
) -> Starlette:
    async def work(request: Request) -> Response:
        try:
            wanted = WORK.validate_json(await request.body())
        except ValidationError:  # Its text quotes the work.
            return Response(status_code=400)
        return StreamingResponse(_lines(jobs.take(wanted)), media_type="application/x-ndjson")

    async def stop(request: Request) -> Response:
        conversation.stop(_id(request))
        return Response(status_code=204)

    async def answer(request: Request) -> Response:
        is_waiting = jobs.answer(_id(request), Answer.model_validate_json(await request.body()))
        return Response(status_code=204 if is_waiting else 410)

    async def forget(request: Request) -> Response:
        side_work.end(_id(request))
        jobs.forget(_id(request))
        return Response(status_code=204)

    async def give_file(request: Request) -> Response:
        first, _, content = (await request.body()).partition(b"\n")
        opened = await attachments.give(
            **request.path_params, given=FileGiven.model_validate_json(first), content=content
        )
        return Response(opened.model_dump_json(), media_type="application/json")

    async def forget_file(request: Request) -> Response:
        await attachments.forget(**request.path_params)
        return Response(status_code=204)

    async def settings(request: Request) -> Response:
        if request.method == "PUT":
            choices = await chosen.change(Settings.model_validate_json(await request.body()))
        else:
            choices = await chosen.choices()
        return Response(choices.model_dump_json(), media_type="application/json")

    async def take_memory(request: Request) -> Response:
        known = Known.model_validate_json(await request.body())
        return Response(status_code=memory.take(known))

    async def give_memory(request: Request) -> Response:
        if not memory.is_there:
            return Response(status_code=404)
        return Response(memory.all().model_dump_json(), media_type="application/json")

    return Starlette(
        routes=[
            Route("/work", work, methods=["POST"]),
            Route("/work/{id}", forget, methods=["DELETE"]),
            Route("/work/{id}/stop", stop, methods=["POST"]),
            Route("/work/{id}/answer", answer, methods=["POST"]),
            Route(FILE, give_file, methods=["PUT"]),
            Route(FILE, forget_file, methods=["DELETE"]),
            Route("/settings", settings, methods=["GET", "PUT"]),
            Route("/memory", take_memory, methods=["PUT"]),
            Route("/memory", give_memory, methods=["GET"]),
        ],
        # Any other name is refused. Else a web site could let its own name lead to this container, and write as the owner.
        middleware=[Middleware(TrustedHostMiddleware, allowed_hosts=[HOST])],
        exception_handlers={ValidationError: _refuse, WrongChoiceError: _refuse},
    )


def _id(request: Request) -> str:
    """It becomes the name of a file, so nothing else may pass."""
    return ID.validate_python(request.path_params["id"])


async def _refuse(request: Request, error: Exception) -> Response:
    return Response(status_code=400)


async def _lines(job: Job) -> AsyncIterator[str]:
    async for event in job.stream():
        yield f"{event.model_dump_json()}\n"
