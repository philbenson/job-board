"""What each kind's routes give a run: one dependency, made for the kind's own model."""

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Request

from job_board.model_runs.one_run import ChatModelFactory, RunServices
from job_board.settings import Settings
from job_board.web.signed_in_person import get_settings


def services_with(
    model_factory: Callable[[], ChatModelFactory | None],
) -> Callable[..., RunServices]:
    """The dependency of the routes whose runs ask the model that ``model_factory`` gives."""

    def services(
        request: Request,
        settings: Annotated[Settings, Depends(get_settings)],
        factory: Annotated[ChatModelFactory | None, Depends(model_factory)],
    ) -> RunServices:
        return RunServices(
            sessionmaker=request.app.state.sessionmaker,
            service_key=settings.model_key_encryption_key.get_secret_value(),
            model_factory=factory,
        )

    return services
