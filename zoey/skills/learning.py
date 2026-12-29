"""Teach Zoey routines and facts, and see or forget what was learned."""

from .. import knowledge
from ..matching import best_name
from ..registry import SKILLS, SkillError, skill


@skill(
    "Learning",
    r"when(?:ever)? i say (?P<command>.+?)(?:,| then| you should| do| i want you to)+ (?P<steps>.+)",
    r"(?:learn|teach you|i'll teach you)(?: how)?(?: to| that)? (?P<command>.+?)(?:: ?|, | by )(?P<steps>.+)",
    whole=True,
)
def teach_routine(zoey, command, steps):
    """Learn a routine: a phrase the user will say, and the steps it should run."""
    return zoey.teach(command.strip("\"'“” "), steps)


@skill("Learning", r"(?:what have you learned|what routines do you know|(?:list|show)(?: me)? (?:my |the |your )?routines)")
def list_routines(zoey):
    """List the routines the user has taught."""
    routines = [r["command"] for r in knowledge.routines.load()]
    return f"You've taught me: {', '.join(routines[:10])}." if routines else "You haven't taught me any yet."


@skill("Learning", r"forget (?:how to |the routine |routine |what to do for )(?P<command>.+)")
def forget_routine(zoey, command):
    """Forget a routine the user taught."""
    name = best_name(command, [r["command"] for r in knowledge.routines.load()])
    if not name:
        raise SkillError(f"I don't have a routine called {command}.")
    zoey.confirm(f"Forget how to do {name}?")
    knowledge.forget(name)
    return f"Forgotten: {name}."


@skill("Learning", r"remember (?:that )?(?P<fact>(?!it$|that$|this$).+)")
def remember_fact(zoey, fact):
    """Remember a fact or preference about the user."""
    knowledge.facts.update(lambda items: items.append(fact) if fact not in items else None)
    return "I'll remember that."


@skill("Learning", r"what do you (?:know|remember) about me")
def list_facts(zoey):
    """Say what is remembered about the user."""
    items = knowledge.facts.load()
    return "You told me: " + ". ".join(items) + "." if items else "You haven't told me anything yet."


@skill("Learning", r"forget (?:that |about )?(?P<fact>(?!it$|that$|this$).+)")
def forget_fact(zoey, fact):
    """Forget a fact about the user."""
    name = best_name(fact, knowledge.facts.load())
    if not name:
        raise SkillError("I don't remember anything like that.")
    knowledge.facts.update(lambda items: items.remove(name))
    return "Forgotten."


@skill("Learning", r"(?:help|what can you do|what are your (?:skills|functions))")
def help_me(zoey):
    """Say what Zoey can do."""
    groups = list(dict.fromkeys(s.group.lower() for s in SKILLS.values()))
    return (
        f"I can help with {', '.join(groups[:-1])} and {groups[-1]}. "
        "Try: open my notes, set a timer for ten minutes, or play some music. "
        "The full list is in my window."
    )
