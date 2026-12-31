"""Search, websites, page summaries, weather and news."""

import json
import re
import urllib.error
import urllib.request
import webbrowser
import xml.etree.ElementTree as ElementTree
from html.parser import HTMLParser
from urllib.parse import quote_plus, urlparse

from .. import knowledge, windows
from ..matching import words
from ..registry import SkillError, skill

SITES = {
    "youtube": "youtube.com", "google": "google.com", "gmail": "mail.google.com",
    "github": "github.com", "whatsapp": "web.whatsapp.com", "instagram": "instagram.com",
    "facebook": "facebook.com", "twitter": "x.com", "x": "x.com", "linkedin": "linkedin.com",
    "reddit": "reddit.com", "netflix": "netflix.com", "amazon": "amazon.com",
    "wikipedia": "wikipedia.org", "chatgpt": "chatgpt.com", "claude": "claude.ai",
    "google drive": "drive.google.com", "google docs": "docs.google.com",
    "google calendar": "calendar.google.com", "google maps": "maps.google.com",
    "stack overflow": "stackoverflow.com", "spotify": "open.spotify.com",
}
SEARCHES = {
    "youtube": "https://www.youtube.com/results?search_query=",
    "google": "https://www.google.com/search?q=",
    "amazon": "https://www.amazon.com/s?k=",
    "wikipedia": "https://en.wikipedia.org/w/index.php?search=",
    "github": "https://github.com/search?q=",
    "google maps": "https://www.google.com/maps/search/",
    "maps": "https://www.google.com/maps/search/",
    "reddit": "https://www.reddit.com/search/?q=",
}
WEATHER = {
    0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "cloudy", 45: "foggy", 48: "foggy",
    51: "drizzly", 53: "drizzly", 55: "drizzly", 61: "lightly raining", 63: "raining",
    65: "raining heavily", 71: "snowing lightly", 73: "snowing", 75: "snowing heavily",
    80: "showery", 81: "showery", 82: "very showery", 95: "stormy", 96: "stormy", 99: "stormy",
}


def fetch(address, limit=3_000_000):
    if urlparse(address).scheme not in ("http", "https"):
        raise SkillError("I can only read web pages.")
    request = urllib.request.Request(
        address, headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "en"}
    )
    try:
        with urllib.request.urlopen(request, timeout=12) as response:
            return response.read(limit).decode("utf-8", "replace")
    except (urllib.error.URLError, OSError, ValueError) as error:
        print(f"[web] {urlparse(address).netloc}: {error}")
        raise SkillError("I couldn't reach that on the internet.") from None


def go_to(site):
    name = " ".join(words(site)) if "." not in site else site.lower()
    name = re.sub(r" (?:in|on|with) (?:any|a|my|the) browser$", "", name)
    if re.fullmatch(r"(?:(?:any|a|my|the) )?browser", name):
        name = "google"  # Not a website, so just open the browser.
    address = SITES.get(name, name)
    if "." not in address:
        address = f"{address.replace(' ', '')}.com"
    webbrowser.open(address if re.match(r"https?://", address) else f"https://{address}")
    return f"Opening {name}."


@skill("Web", r"(?:go to|visit|open) (?:the )?(?:website |site )(?P<site>.+)", r"(?:go to|visit) (?P<site>\S+\.\S+|" + "|".join(SITES) + ")")
def open_website(zoey, site):
    """Open a website or online service, such as YouTube, GitHub, Gmail or bbc.com."""
    return go_to(site)


@skill(
    "Web",
    r"(?:search|look)(?: (?P<site>youtube|google|amazon|wikipedia|github|maps|google maps|reddit))? (?:for|up) (?P<query>.+)",
    r"(?:search|look) (?:for |up )?(?P<query>.+?) (?:on|in) (?P<site>youtube|google|amazon|wikipedia|github|google maps|maps|reddit)",
    r"google (?P<query>.+)",
)
def search_web(zoey, query, site="google"):
    """Search the web, or one site such as youtube, amazon or wikipedia. Only when asked
    to search, or for what changes daily, such as prices, results or opening hours."""
    # "look for cats on youtube" can match the first phrase, with the site inside the query.
    found = re.fullmatch(rf"(.+) (?:on|in) ({'|'.join(SEARCHES)})", query, re.I)
    if found:
        query, site = found.groups()
    webbrowser.open(SEARCHES.get(site.lower(), SEARCHES["google"]) + quote_plus(query))
    return f"Searching {site.lower()} for {query}."


class PageText(HTMLParser):
    SKIP = {"script", "style", "noscript", "nav", "footer", "header", "svg", "form"}

    def __init__(self):
        super().__init__()
        self.depth = 0
        self.parts = []

    def handle_starttag(self, tag, attrs):
        self.depth += tag in self.SKIP

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.depth:
            self.depth -= 1

    def handle_data(self, data):
        if not self.depth and data.strip():
            self.parts.append(data.strip())


def current_page():
    """Read the address of the page in the browser, without touching it."""
    address = windows.powershell(r"""
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
$A = [Windows.Automation.AutomationElement]
$names = 'msedge','chrome','opera','brave','firefox'
$edit = New-Object Windows.Automation.PropertyCondition $A::ControlTypeProperty, ([Windows.Automation.ControlType]::Edit)
foreach ($p in Get-Process $names -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowTitle -and $_.MainWindowTitle -ne 'Zoey' }) {
  foreach ($box in $A::FromHandle($p.MainWindowHandle).FindAll('Descendants', $edit)) {
    if ($box.Current.Name -match 'address|search bar') {
      $box.GetCurrentPattern([Windows.Automation.ValuePattern]::Pattern).Current.Value; exit 0 } } }
""")
    address = address.splitlines()[0].strip() if address else ""
    if not address or " " in address or "." not in address:
        raise SkillError("I can't see a web page open in your browser.")
    return address if re.match(r"https?://", address) else f"https://{address}"


@skill("Web", r"(?:summari[sz]e|read(?: me| out)?|what does) (?:this|the|that) (?:web ?)?(?:page|site|website|article)(?: say)?(?: to me)?")
def summarise_page(zoey):
    """Summarise the web page that is open in the browser."""
    page = PageText()
    page.feed(fetch(current_page()))
    text = " ".join(page.parts)[:14000]
    if len(text) < 200:
        raise SkillError("I couldn't read that page. It may need you to be signed in.")
    return zoey.write("Summarise this web page in three short spoken sentences.", text)


def my_city(zoey):
    city = knowledge.settings.load().get("city")
    if not city:
        city = zoey.ask("Which city are you in?").strip(" .")
        city = re.sub(r"^(?:i'm in|i am in|i live in|it's|in) ", "", city, flags=re.I)
        knowledge.settings.update(lambda s: s.update(city=city))
    return city


def weather_report(city):
    places = json.loads(fetch(
        f"https://geocoding-api.open-meteo.com/v1/search?count=1&name={quote_plus(city)}"
    )).get("results")
    if not places:
        raise SkillError(f"I couldn't find a place called {city}.")
    spot = places[0]
    data = json.loads(fetch(
        "https://api.open-meteo.com/v1/forecast?current=temperature_2m,weather_code"
        "&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max"
        f"&forecast_days=1&timezone=auto&latitude={spot['latitude']}&longitude={spot['longitude']}"
    ))
    now, day = data["current"], data["daily"]
    return (
        f"It's {now['temperature_2m']:.0f} degrees and {WEATHER.get(now['weather_code'], 'mixed')} "
        f"in {spot['name']}. Today's high is {day['temperature_2m_max'][0]:.0f} and the low is "
        f"{day['temperature_2m_min'][0]:.0f}, with a {day['precipitation_probability_max'][0] or 0} "
        "percent chance of rain."
    )


@skill("Web", r"(?:what(?:'s| is) |watch |how(?:'s| is) |tell me )?(?:the )?weather(?: like)?(?: today| now)?(?: in (?P<city>.+?))?(?: today| now)?", r"(?:is it going to|will it) rain(?: today)?(?: in (?P<city>.+?))?(?: today| tonight)?")
def weather(zoey, city=""):
    """Say today's weather, including rain, in the user's city or another one."""
    if re.fullmatch(r"(?:my|this|our) (?:city|area|town|place|location)", city, re.I):
        city = ""
    return weather_report(city or my_city(zoey))


def as_sentence(text):
    return text if text[-1:] in ".?!" else f"{text}."


def headlines(topic="", count=4):
    address = "https://news.google.com/rss"
    address += f"/search?q={quote_plus(topic)}&hl=en" if topic else "?hl=en"
    try:
        items = ElementTree.fromstring(fetch(address)).iter("item")
    except ElementTree.ParseError:
        raise SkillError("I couldn't read the news just now.") from None
    titles = [re.sub(r" - [^-]+$", "", item.findtext("title", "")) for item in items]
    return titles[:count]


@skill("Web", r"(?:what(?:'s| is) |tell me |read me |give me )?(?:the )?(?:latest |today's )?(?:news|headlines)(?: today)?(?: (?:about|on) (?P<topic>.+))?")
def news(zoey, topic=""):
    """Read the latest news headlines, optionally about a topic."""
    titles = headlines(topic)
    return "Here are the headlines. " + " ".join(as_sentence(t) for t in titles) if titles else "I found no news on that."
