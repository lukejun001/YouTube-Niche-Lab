"""Curated, distinct creative formats; hypotheses, not proven opportunities.

Concepts a chatbot promotes from discovery are kept in state/concepts-extra.json (our own text, kept
permanently) and join the curated list everywhere: scout, research, gates. Set NICHE_LAB_EXTRAS=0 to ignore them.
"""

import json
import os
import re
from datetime import date
from pathlib import Path

IDEAS = [
    [
        "evolution-games",
        "Evolutionary games",
        "game theory",
        "A population of creatures plays different cooperation strategies; change one rule per episode.",
        "Can generosity survive a world where every favor costs energy?",
        "Python, agent simulation, SVG",
        "agent based cooperation simulation",
        "evolutionary game theory simulation",
        "biology",
        "cooperation evolution",
    ],
    [
        "city-lab",
        "City experiments",
        "urban planning",
        "Run identical simulated neighborhoods with one changed transportation rule.",
        "Can a city survive without traffic lights?",
        "SUMO, OpenStreetMap, Python",
        "traffic simulation urban planning",
        "city traffic experiment simulation",
        "engineering",
        "traffic congestion",
    ],
    [
        "infrastructure-race",
        "Invisible infrastructure races",
        "electrical grids",
        "Follow competing flows through cutaway models of ordinary infrastructure.",
        "What actually happens when every household turns on the kettle?",
        "Python, SVG, Blender",
        "power grid animation how it works",
        "electrical grid electricity demand explained",
        "engineering",
        "electric power grid",
    ],
    [
        "shipping-puzzle",
        "Logistics puzzles",
        "shipping",
        "Create a constrained port or warehouse puzzle and reveal an optimized solution.",
        "Can one port process twice as many containers without expanding?",
        "Python, OR-Tools, SVG",
        "container port logistics simulation",
        "shipping logistics animation",
        "engineering",
        "container port logistics",
    ],
    [
        "animal-senses",
        "Animal perception",
        "animal navigation",
        "Render the same environment through different empirically grounded sensory systems.",
        "What does the same coastline look like to a migrating bird?",
        "Blender, Python, annotated overlays",
        "bird navigation magnetic field explained",
        "animal senses visualization",
        "biology",
        "avian magnetoreception",
    ],
    [
        "economic-islands",
        "Microeconomies in a box",
        "economics",
        "Simulate invented islands with explicit economic rules and show unintended effects.",
        "What if a town banned every middleman?",
        "Python, agent models, SVG",
        "economy simulation agent based",
        "economics experiment simulation",
        "economics",
        "agent based economic model",
    ],
    [
        "data-mysteries",
        "Data detective stories",
        "data analysis",
        "Use public datasets to solve one surprising question with a reproducible notebook.",
        "Why do some cities cool down faster at night?",
        "Python, DuckDB, NOAA data",
        "data visualization documentary city heat",
        "urban heat island explained animation",
        "earthscience",
        "urban heat island",
    ],
    [
        "design-evolution",
        "Design evolution battles",
        "engineering",
        "Show why an object changed shape across decades, then test simplified designs.",
        "Why did airplane windows become rounded?",
        "Blender, Python, public-domain diagrams",
        "engineering design evolution explained",
        "why airplane windows round",
        "engineering",
        "aircraft window stress",
    ],
    [
        "language-lab",
        "Languages changing in real time",
        "linguistics",
        "Animate a fictional word evolving as populations split and reconnect, grounded in linguistics.",
        "How does one word become ten languages?",
        "Python, SVG, Wiktionary with attribution",
        "language evolution animation",
        "sound change linguistics explained",
        "linguistics",
        "historical linguistics sound change",
    ],
    [
        "visual-riddles",
        "Physics prediction puzzles",
        "physics",
        "Let viewers choose an outcome before a real simulation reveals the answer.",
        "Which of these two paths gets a ball to the bottom first?",
        "Python, Manim, simple physics",
        "physics prediction puzzle animation",
        "brachistochrone explained animation",
        "physics",
        "brachistochrone",
    ],
    [
        "map-counterfactual",
        "Map-based counterfactuals",
        "economic history",
        "Compare bounded historical alternatives using sourced maps, explicitly labeled speculation.",
        "What changes if a major canal never opens?",
        "Natural Earth, QGIS, Python",
        "panama canal alternate history map",
        "historical trade routes animated map",
        "history",
        "panama canal trade",
    ],
    [
        "ecosystem-rules",
        "Ecosystems with one changed rule",
        "ecology",
        "Use a transparent model and visualize ecological tradeoffs, not invented facts.",
        "What happens if every predator becomes nocturnal?",
        "Python, cellular simulation",
        "ecosystem simulation predator prey",
        "predator prey animation experiment",
        "biology",
        "predator prey dynamics",
    ],
    [
        "everyday-algorithms",
        "Algorithms hiding in ordinary life",
        "computer science",
        "Turn an algorithm into a visible race and show why the tradeoff matters.",
        "How does a delivery service decide which house comes first?",
        "Python, NetworkX, SVG",
        "routing algorithm visualization delivery",
        "algorithms explained everyday life",
        "stackoverflow",
        "vehicle routing",
    ],
    [
        "tiny-world-fiction",
        "Fictional tiny worlds",
        "fiction",
        "A recurring fictional world with transparent rules, audience votes and emergent plot twists.",
        "A village gets only one invention every generation. What do viewers choose?",
        "Python, original sprites, Blender",
        "world simulation storytelling",
        "civilization simulation story",
        "worldbuilding",
        "fictional societies",
    ],
    [
        "material-microscope",
        "Materials under an impossible microscope",
        "materials science",
        "Show physical mechanisms with simplified microstructure animation and credible sources.",
        "Why does bending a metal paperclip make it snap?",
        "Blender, Manim, Python",
        "metal fatigue animation explained",
        "materials science microstructure animation",
        "physics",
        "metal fatigue",
    ],
    [
        "consumer-choices",
        "Decision traps as games",
        "psychology",
        "Make original choice experiments with transparent hypothetical outcomes.",
        "Would you rather lose a guaranteed dollar or gamble to keep it?",
        "HTML, Python, original motion graphics",
        "behavioral economics experiment animation",
        "decision making psychology game",
        "psychology",
        "loss aversion",
    ],
    [
        "audio-world",
        "Sound made visible",
        "acoustics",
        "Use computed waveforms and original sounds to make acoustic puzzles visible.",
        "Why does a room make some notes sound louder?",
        "Python, NumPy, FFmpeg",
        "room acoustics animation explained",
        "sound wave visualization resonance",
        "physics",
        "room acoustics",
    ],
    [
        "micro-history",
        "One object's journey through history",
        "history",
        "Track an ordinary object through changing labor, prices and technology with sourced illustrations.",
        "How did a single ice cube become cheap?",
        "Wikimedia Commons, Blender, Python",
        "history of refrigeration animation",
        "ice trade history documentary",
        "history",
        "history of refrigeration",
    ],
    [
        "puzzle-economy",
        "Build a market from viewer rules",
        "economics",
        "Audience chooses the next fictional market rule; show simulated consequences.",
        "The comments get to choose whether this town has a minimum price.",
        "Python, agent simulation, original graphics",
        "market economy simulation game",
        "economic simulation experiment",
        "economics",
        "market price controls",
    ],
    [
        "portfolio-show",
        "Audience-controlled portfolio",
        "finance",
        "Real or paper portfolio decisions with disclosed rules and a running story; not faceless.",
        "Can the comments beat a benchmark over 30 episodes?",
        "Python charts, screen recording, human camera",
        "audience controls my stock portfolio",
        "letting viewers choose stocks challenge",
        "money",
        "stock portfolio",
    ],
    [
        "weather-visual",
        "Weather puzzles from real data",
        "weather",
        "Replay one unusual weather pattern through open maps and simple explanatory models.",
        "Why did one neighborhood flood while another stayed dry?",
        "NOAA, Python, map graphics",
        "weather radar explained animation",
        "urban flooding data visualization",
        "earthscience",
        "urban flooding",
    ],
    [
        "machines-inside",
        "Machines in cross section",
        "manufacturing",
        "Build reusable component rigs to show a mechanism through an impossible camera.",
        "What happens inside a vending machine after you press buy?",
        "Blender, original meshes",
        "vending machine mechanism animation",
        "how machines work cross section animation",
        "engineering",
        "vending machine mechanism",
    ],
    [
        "food-lab",
        "Food science prediction games",
        "food science",
        "Use evidence-led diagrams and clearly labeled models for culinary outcomes.",
        "Which bread dough traps the most gas?",
        "Python, Blender, public research",
        "food science animation bread fermentation",
        "cooking chemistry explained animation",
        "cooking",
        "bread fermentation",
    ],
    [
        "map-incentives",
        "Borders and incentives",
        "geography",
        "Overlay historical geography with one economic mechanism and explicit uncertainty.",
        "Why do two neighboring towns grow at completely different speeds?",
        "Natural Earth, World Bank, Python",
        "geography economic development maps",
        "why cities grow animated map",
        "economics",
        "urban economic geography",
    ],
]
FIELDS = ("id", "name", "subject", "premise", "pilot", "tools", "query_a", "query_b", "stack_site", "research_query")


EXTRA = Path("state/concepts-extra.json")


def curated():
    return [dict(zip(FIELDS, row)) for row in IDEAS]


def extra_concepts(path=None):
    path = Path(path or EXTRA)
    if os.environ.get("NICHE_LAB_EXTRAS", "1") == "0" or not path.is_file():
        return []
    try:
        items = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    known = {c["id"] for c in curated()}
    out = []
    for c in items if isinstance(items, list) else []:
        if isinstance(c, dict) and all(isinstance(c.get(f), str) and c[f].strip() for f in FIELDS) \
                and c["id"] not in known:
            known.add(c["id"])
            out.append({f: c[f] for f in FIELDS} | {"origin": c.get("origin", "discovered")})
    return out


def concepts():
    return curated() + extra_concepts()


def add_concept(concept, path=None, origin=""):
    """Validate and store one discovered concept. Returns it with its id."""
    path = Path(path or EXTRA)
    c = {f: str(concept.get(f, "")).strip() for f in FIELDS}
    c["id"] = re.sub(r"[^a-z0-9]+", "-", (c["id"] or c["name"]).lower()).strip("-")[:40]
    missing = [f for f in FIELDS if not c[f]]
    if missing:
        raise ValueError(f"Missing fields: {missing}. Every concept needs {FIELDS}")
    items = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []
    if any(x.get("id") == c["id"] for x in curated() + items):
        raise ValueError(f"A concept with id {c['id']} already exists")
    items.append(c | {"origin": origin or "discovered", "added": date.today().isoformat()})
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8")
    return c
