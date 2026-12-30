"""One person's search: the titles and places a posting must reach to be scored.

A job board's feed is fetched whole, so most of what is stored is no work of
this person's. This says which postings are, and for the rest, why not.

Invariant: places narrow a search only once the person has answered where they
will work. Someone who gave target titles alone is sent every place.
"""

from dataclasses import dataclass, field
from typing import Literal

from job_board.job_search.places import WantedPlaces, wanted_places
from job_board.job_search.title_matching import TitleSearch, title_search
from job_board.profiles.profile import Profile

# What put a posting outside a search: its title, or else its place.
type Outside = Literal["title", "place"]


@dataclass(frozen=True)
class Search:
    """A person's search, made once and asked about each posting."""

    # The person's own words, kept out of every repr and so out of every traceback.
    titles: TitleSearch = field(repr=False)
    places: WantedPlaces | None = field(repr=False)

    def outside(
        self, title: str, company: str | None, location: str | None, workplace: str | None
    ) -> Outside | None:
        """Why a posting is outside this search, or None when it is inside."""
        if not self.titles.finds(title):
            return "title"
        if self.places is not None and not self.places.suit(company, location, workplace):
            return "place"
        return None


def search_for(profile: Profile) -> Search:
    """The search a profile asks for: its target and nearby titles, and its places."""
    nearby = profile.title_range.nearby_titles if profile.title_range else []
    places = None if profile.places is None else wanted_places(profile.places)
    return Search(title_search((*profile.target_titles, *nearby)), places)
