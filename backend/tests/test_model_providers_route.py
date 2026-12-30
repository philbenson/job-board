"""``GET /model-providers``: whose keys can be saved, their pages, and about their costs."""

from collections.abc import Iterator

import pytest
from profile_requests import REFUSED_BODY, Someone, client_for

from job_board.provider_choice.cost_estimates import estimates
from job_board.provider_choice.routes import ProvidersToChoose
from job_board.providers.google import GOOGLE
from job_board.providers.named import PROVIDERS
from job_board.table_codes import PURPOSES


@pytest.fixture
def someone(migrated_database_url: str) -> Iterator[Someone]:
    person = Someone(migrated_database_url)
    yield person
    person.remove()


async def test_gives_each_provider_with_its_pages_its_model_and_its_likely_costs(
    someone: Someone,
) -> None:
    async with client_for(someone.database_url) as client:
        response = await client.get("/model-providers", headers=someone.headers)

    assert response.status_code == 200
    answer = response.json()
    a_day = {name: most for name, most in answer.items() if name != "providers"}
    assert a_day == {
        "ratings_a_day": 100,
        "questions_a_day": 20,
        "briefs_a_day": 10,
        "tailored_resumes_a_day": 10,
    }
    assert [provider["code"] for provider in answer["providers"]] == [
        "anthropic",
        "openai",
        "google",
    ]
    costs = [provider.pop("costs") for provider in answer["providers"]]
    assert answer["providers"][1] == {
        "code": "openai",
        "name": "OpenAI",
        "model": "GPT-6.2 Sol",
        "not_permitted_advice": "",
        "keys_page": {
            "name": "API keys page",
            "address": "https://platform.openai.com/api-keys",
        },
        "turn_off_page": {
            "name": "API keys page",
            "address": "https://platform.openai.com/api-keys",
        },
        "limits_page": {
            "name": "Limits page",
            "address": "https://platform.openai.com/settings/organization/limits",
        },
        "usage_page": {
            "name": "Usage page",
            "address": "https://platform.openai.com/settings/organization/usage",
        },
        "prices_page": {
            "name": "current prices",
            "address": "https://developers.openai.com/api/docs/pricing",
        },
        "prices_read_on": "2026-12-24",
    }
    # What a refusal at the save says is what the page says of one later.
    assert answer["providers"][2]["not_permitted_advice"] == GOOGLE.not_permitted_advice != ""
    # Google's documentation makes a key in one place and turns it off in another.
    assert answer["providers"][2]["turn_off_page"] == {
        "name": "credentials page",
        "address": "https://console.cloud.google.com/apis/credentials",
    }
    for provider, answered in zip(PROVIDERS.values(), costs, strict=True):
        assert answered == {
            kind: pytest.approx(float(cents), abs=0.5)
            for kind, cents in vars(estimates(provider)).items()
        }
        assert all(type(cents) is int for cents in answered.values())


def test_there_is_a_daily_limit_for_each_use_of_a_key_but_the_interview() -> None:
    limits = [name for name in ProvidersToChoose.model_fields if name.endswith("_a_day")]
    assert len(limits) == len(PURPOSES) - 1, (
        f"ProvidersToChoose in provider_choice/routes.py has {', '.join(limits)}. It needs one for "
        f"each of {', '.join(PURPOSES)}, but for the interview, which has a limit of its own and "
        "none a day. Give the new one there and in the answer of read_model_providers, and say it "
        "in KeyCosts, in frontend/src/components/modelKey/KeyStepParts.tsx. If the new use has "
        "none a day either, leave it out here, as the interview is"
    )


async def test_answers_nobody_who_is_not_signed_in(migrated_database_url: str) -> None:
    async with client_for(migrated_database_url) as client:
        response = await client.get("/model-providers")

    assert (response.status_code, response.content) == (401, REFUSED_BODY)
