"""Applicability checks for selected employee policy evidence."""

import re

BENEFITS = "benefits-plan"
PARENTAL_FILING = "parental-leave-filing"
TEAM_PURCHASE = "team-procurement"

_PLAN = re.compile(
    r"\b(?:coverage notices?|benefits? (?:guides?|notices?|plans?|enrollment)|"
    r"(?:health|medical|dental|vision) (?:insurance|plans?|coverage))\b",
    re.I,
)
_YEAR = re.compile(r"\b20\d{2}\b")
_PLAN_YEAR = re.compile(r"\b(20\d{2})\s+plan year\b", re.I)
_DATED_RESOURCE = re.compile(
    r"\b(20\d{2})\s+(?:(?:US )?Benefits|Annual Rights|Coverage (?:Notice|Summary)|(?:Medical|Health) Plans?)\b",
    re.I,
)
_ARCHIVE = re.compile(r"\b(?:archived|historical)\b", re.I)
_PARENTAL = re.compile(
    r"\b(?:parental|maternity|paternity|adoption) leave\b|\bnew[- ]parent leave\b", re.I
)
_OTHER_LEAVE = re.compile(r"\b(?:sick|caregiver|military|bereavement|medical) leave\b", re.I)
_GROWING_FAMILY = re.compile(
    r"\b(?:expecting (?:a|our|my) (?:baby|child)|(?:baby|child) (?:is )?due|"
    r"newborn|birth of (?:a|my|our) child|adopting (?:a|our) child|new (?:baby|child))\b",
    re.I,
)
_REQUEST = re.compile(
    r"\b(?:how|where|which)\b.{0,80}\b(?:request|apply|submit|file|initiate|start|enter|send)\b|"
    r"\b(?:how to|steps (?:to|for)|process (?:to|for)|procedure (?:to|for))\b.{0,45}"
    r"\b(?:request|apply|submit|file|initiate|start|filing|requesting)\b|"
    r"\b(?:where|how)\b.{0,60}\b(?:application|paperwork|filing)\b|"
    r"\bwhat (?:do|should) (?:i|we|you) (?:need to )?do (?:to|next)\b",
    re.I,
)
_FILING_SECTION = re.compile(
    r"\b(?:how to (?:initiate|request|apply|file|submit)|(?:filing|application|request|submission) (?:procedure|instructions|process))\b",
    re.I,
)
_US_LABEL = re.compile(
    r"(?:\*{0,2})(?:USA|U\.S\.A?\.?|US|United States)(?: employees)?(?: and Canada)?(?:\*{0,2})\s*:",
    re.I,
)
_FILING_STEP = re.compile(
    r"\b(?:submit|enter|file|send|request|apply)\b.{0,100}\b(?:leave|application|form|request)\b"
    r".{0,80}\b(?:in|to|through|via|using)\b",
    re.I,
)
_TEAM = re.compile(
    r"\b(?:team|department|organization|organisation|business unit|company[- ]wide|shared)\b", re.I
)
_SOFTWARE = re.compile(
    r"\b(?:software|saas|subscriptions?|licenses?|licences?|applications?|apps?|tools?)\b", re.I
)
_PURCHASE = re.compile(
    r"\b(?:request|buy|purchase|procure|order|acquire|licen[cs]e|subscribe|new|procurement)\w*\b",
    re.I,
)
_INDIVIDUAL = re.compile(
    r"\b(?:individual[- ](?:work )?use|individual bulk access|personal use|single user)\b", re.I
)
_INDIVIDUAL_INSTRUCTION = re.compile(
    r"\b(?:for (?:your )?(?:own |individual |personal )(?:work )?use|"
    r"if you require an? individual|individual bulk access request)\b",
    re.I,
)
_INTAKE = re.compile(
    r"\b(?:submit|create|open|start|make|enter)\b.{0,65}\b(?:Zip|purchase|procurement) (?:request|intake)\b",
    re.I,
)
_REVIEW = re.compile(
    r"\b(?:it|security) (?:review|(?:new )?software questionnaire)\b|"
    r"\bnew software (?:purchases?|vendors?)\b.{0,60}\b(?:review|questionnaire)\w*\b",
    re.I,
)

FILING_LIMIT = "The sources support the information below, but I could not verify how to file this leave request in your location."
PURCHASE_LIMIT = "I could not verify all applicable team purchasing steps. Check the Procurement handbook and confirm the intake for your purchase."
PLAN_LIMIT = "I could not verify coverage for that plan year in the available sources."


def policy_intent(question):
    if _PLAN.search(question):
        return BENEFITS
    if parental_topic(question) and asks_filing(question):
        return PARENTAL_FILING
    if _TEAM.search(question) and _SOFTWARE.search(question) and _PURCHASE.search(question):
        return TEAM_PURCHASE
    return ""


def parental_topic(text):
    return bool(
        _PARENTAL.search(text)
        or (_GROWING_FAMILY.search(text) and re.search(r"\b(?:leave|time off)\b", text, re.I))
    )


def plan_year(question):
    years = set(_YEAR.findall(question))
    return next(iter(years)) if len(years) == 1 else None


def asks_filing(question):
    return bool(_REQUEST.search(question))


def filing_section(passage):
    headings = " ".join(passage["section"])
    return bool(_PARENTAL.search(headings) and _FILING_SECTION.search(headings))


def us_filing_step(passage, text):
    return filing_section(passage) and bool(
        _US_LABEL.match(text.lstrip()) and _FILING_STEP.search(text)
    )


def team_intake(text):
    return bool(_INTAKE.search(text))


def team_source(row, source):
    label = " ".join((row["title"], *row["section"]))
    return (
        source.get("category") == "procurement"
        and not _INDIVIDUAL.search(f"{source['path']} {label}")
        and (source["path"].endswith("/procurement/_index.md") or bool(_SOFTWARE.search(label)))
    )


def segment_applicable(intent, question, passage, text):
    if intent == BENEFITS:
        year = plan_year(question)
        labelled = set(_PLAN_YEAR.findall(" ".join(passage["section"])))
        return (
            year is not None
            and not _ARCHIVE.search(" ".join(passage["section"]))
            and (labelled or set(_DATED_RESOURCE.findall(text))) == {year}
            and set(_YEAR.findall(text)) <= {year}
        )
    if intent == PARENTAL_FILING:
        if filing_section(passage):
            return us_filing_step(passage, text)
        heading = " ".join((passage["title"], *passage["section"]))
        if _OTHER_LEAVE.search(heading):
            return False
        return bool(_PARENTAL.search(heading) or _PARENTAL.search(text))
    if intent == TEAM_PURCHASE:
        return not _INDIVIDUAL_INSTRUCTION.search(text) and bool(
            team_intake(text) or _REVIEW.search(text)
        )
    return True
