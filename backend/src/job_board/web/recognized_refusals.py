"""The refusals that the web app tells from others of their status, by the sentence.

A mark that was already gone counts as taken back, say, where another 404 is a failure.
Each sentence is a type of its own here, so the API's description gives it word for word,
and a sentence reworded here fails the web app's type check until its copy follows.

A route that raises one of the sentences declares the body that goes with it.
"""

from typing import Literal

from pydantic import BaseModel

NoSuchLeadSentence = Literal["no such lead"]
NoSuchMarkSentence = Literal["no such mark"]
NoSuchUpdateSentence = Literal["no such update"]
NoSuchLinkSentence = Literal["no such link"]
NoSuchDocumentSentence = Literal["no such document"]
ReadingBusySentence = Literal["Resume reading is busy; try again in a minute"]
CheckingBusySentence = Literal["A check is already running; try again in a moment"]

NO_SUCH_LEAD: NoSuchLeadSentence = "no such lead"
NO_SUCH_MARK: NoSuchMarkSentence = "no such mark"
NO_SUCH_UPDATE: NoSuchUpdateSentence = "no such update"
NO_SUCH_LINK: NoSuchLinkSentence = "no such link"
NO_SUCH_DOCUMENT: NoSuchDocumentSentence = "no such document"
READING_BUSY: ReadingBusySentence = "Resume reading is busy; try again in a minute"
CHECKING_BUSY: CheckingBusySentence = "A check is already running; try again in a moment"


class LeadNotThere(BaseModel):
    detail: NoSuchLeadSentence


class MarkNotThere(BaseModel):
    detail: NoSuchMarkSentence


class MarkOrUpdateNotThere(BaseModel):
    detail: NoSuchMarkSentence | NoSuchUpdateSentence


class LinkNotThere(BaseModel):
    detail: NoSuchLinkSentence


class DocumentNotThere(BaseModel):
    detail: NoSuchDocumentSentence


class ResumeReadingBusy(BaseModel):
    detail: ReadingBusySentence


class TitleCheckBusy(BaseModel):
    detail: CheckingBusySentence
