"""Checks an answer sentence by sentence before the visitor sees it (prompt v24).

A streamed claim can't be taken back, so text is held until its sentence is complete:

* a false claim about who is answering or who made this chatbot (``identity.py``) becomes
  ``PLAIN_IDENTITY_REPLY`` and ends the answer, in every corpus;
* a claim that the visitor's messages are not kept (``chat_privacy.py``) becomes
  ``PRIVACY_REPLY``, in every corpus;
* a claim that the latest role is still on, or over (``recent_role.py``), becomes the owner's
  approved line or gets a tense that stays true, in every corpus;
* a placeholder copied from the prompt's examples ("I built <system>") is left out, in every
  corpus;
* on About Basel, a claim that a personal-only technology was used at work is corrected
  (``tech_facts.py``), a skill told at a place where the fact sheet doesn't have it is put right,
  "I led" becomes what the sources say my part was, "led teams that" leaves a sentence with results
  that no source says I led, a result of other work is left out,
  a line of the sheet itself ends the answer (prompt v28), and a technology of the question
  that the answer never named is added at the end. Every other sentence is sent as the model
  wrote it.
"""

import re

from services.glassbox.chat_privacy import PRIVACY_REPLY, false_privacy
from services.glassbox.fact_sheet import recites_sheet, with_sheet
from services.glassbox.identity import PLAIN_IDENTITY_REPLY, false_identity
from services.glassbox.providers.base import ABSTENTION_ANSWER, is_exact_abstention
from services.glassbox.recent_role import checked_role, recent_role_reply
from services.glassbox.role_fit import is_role_fit_question
from services.glassbox.tech_facts import corrected, led, led_group, own_result, placed, skipped

_SENTENCE_END = re.compile(
    r"[.!?](?<!\be\.g\.)(?<!\bi\.e\.)(?<!\bU\.S\.)[\"'”’)\]*]*\s+|\n+", re.IGNORECASE
)
# After a sentence became the fact, "these technologies" would mean the personal ones.
_POINTS_BACK = re.compile(r"\b(?:these|those) (?:technologies|tools|services|platforms)\b", re.I)
# "<system>", unless the sources have it. The clause goes, or else the whole sentence.
_PLACEHOLDER = re.compile(r"<\$?[A-Za-z][^<>\n]{0,80}>")
_LAST_CLAUSE = re.compile(r",? (?:but|and) (?:(?!\b(?:but|and)\b)[^<])*<.*?([.!?]?)$", re.DOTALL)
# Nova Lite writes "used.NET".
_GLUED_NET = re.compile(r"(?<=[a-z,])(?=\.NET\b)")
# "Yes!" or "No." alone is judged with the sentence it introduces.
_MIN_WORDS = 3


class AnswerGate:
    """``push`` returns what may be sent now, ``flush`` the rest at the end."""

    def __init__(self, question: str, chunks: list, corpus: str) -> None:
        self._question, self._chunks = question, with_sheet(chunks, corpus)
        self._about_me = corpus == "about_me"
        self._job_fit = self._about_me and is_role_fit_question(question)
        self._sent = ""
        # Text of the unfinished sentence (the API logs it when the visitor stops).
        self.held = ""
        # Why a fixed line ended the answer early, "" while it runs.
        self.ended = ""
        self.corrections = 0
        self._after_fact = False

    def push(self, text: str) -> str:
        self.held += text
        out, start = "", 0
        for end in _SENTENCE_END.finditer(self.held):
            if not self._sent and is_exact_abstention(self.held) and not out:
                break  # a line may still replace it (small_talk.py)
            if len(self.held[start : end.end()].split()) >= _MIN_WORDS:
                out += self._check(self.held[start : end.end()])
                start = end.end()
        self.held = self.held[start:]
        return out

    def flush(self) -> str:
        out, self.held = self._check(self.held), ""
        answer = self._sent
        if self.corrections and not answer.strip():
            return ABSTENTION_ANSWER  # nothing was left to say
        if not self._about_me or not answer.strip() or self.ended:
            return out
        added = "" if is_exact_abstention(answer) else skipped(self._question, self._chunks, answer)
        if added:
            self.corrections += 1
            out += added if answer[-1].isspace() else f" {added}"
        return out

    def _check(self, sentence: str) -> str:
        if self.ended or not sentence:
            return ""
        sentence = _GLUED_NET.sub(" ", sentence)
        body = sentence.rstrip()
        space = sentence[len(body) :]
        if self._has_placeholder(body):
            self.corrections += 1
            body = _LAST_CLAUSE.sub(r"\1", body)
            if self._has_placeholder(body):
                return ""
            sentence = body + space
        role = checked_role(self._question, self._sent, body)
        if false_identity(sentence):
            self.ended = "identity_replaced"
            sentence = PLAIN_IDENTITY_REPLY
        elif false_privacy(sentence):
            self.corrections += 1
            sentence = "" if PRIVACY_REPLY in self._sent else PRIVACY_REPLY + space
        elif role and role == recent_role_reply():
            self.corrections += role != body
            sentence = "" if role in self._sent else role + space
        elif self._job_fit and is_exact_abstention(sentence):
            self.corrections += 1  # "... I don't know from what I have." beside the answer
            sentence = ""
        elif not self._about_me:
            self.corrections += role != body
            sentence = role + space
        elif recites_sheet(sentence):
            # The sheet is for answers, not a page to read out (prompt v28).
            self.ended = "sheet_recited"
            sentence = ABSTENTION_ANSWER
        else:
            fixed = corrected(self._question, self._chunks, role, first=not self._sent.strip())
            if fixed == role:
                fixed = led_group(self._chunks, placed(self._chunks, role))
                fixed = led(self._question, self._chunks, fixed)
                fixed = own_result(self._chunks, fixed)
            if self._after_fact and _POINTS_BACK.search(body):
                fixed = ""
            self._after_fact = fixed != body and "never for an employer" in fixed
            if fixed != body:
                self.corrections += 1
                # The same fact twice says nothing new.
                sentence = "" if fixed in self._sent else fixed + sentence[len(body) :]
        self._sent += sentence
        return sentence

    def _has_placeholder(self, text: str) -> bool:
        return any(
            not any(found in chunk.text for chunk in self._chunks)
            for found in _PLACEHOLDER.findall(text)
        )


def check_answer(question: str, chunks: list, corpus: str, answer: str) -> str:
    """The non-streaming form (the answer eval)."""
    gate = AnswerGate(question, chunks, corpus)
    return gate.push(answer) + gate.flush()
