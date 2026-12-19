from dataclasses import dataclass
import re

from .concepts import concepts


@dataclass(frozen=True)
class Niche:
    id: str
    subject: str
    article: str
    format: str
    query: str
    alternatives: tuple
    advantage: str
    pilot: str
    concept: str = ""  # curated concept id, for hypotheses that come from concepts.py


SUBJECTS = [
    ("Electrical grids", "Electrical grid", "power grid", "blackout propagation"),
    ("Water networks", "Water supply network", "water distribution network", "pressure changes"),
    ("Rail networks", "Rail transport", "rail network", "train routing"),
    ("Shipping logistics", "Containerization", "container shipping", "port congestion"),
    ("Urban planning", "Urban planning", "urban planning", "street design"),
    ("Architecture", "Architecture", "architecture engineering", "building design"),
    ("Aviation systems", "Air traffic control", "air traffic control", "flight scheduling"),
    ("Bridges", "Bridge", "bridge engineering", "load distribution"),
    ("Supply chains", "Supply chain", "supply chain logistics", "inventory bottlenecks"),
    ("Internet routing", "Routing", "internet routing", "packet delivery"),
    ("Cybersecurity", "Computer security", "cybersecurity concepts", "defensive network design"),
    ("Space exploration", "Space exploration", "space exploration", "orbital trajectories"),
    ("Astronomy", "Astronomy", "astronomy", "stellar evolution"),
    ("Climate systems", "Climate system", "climate systems", "feedback loops"),
    ("Ocean science", "Oceanography", "ocean science", "ocean circulation"),
    ("Evolution", "Evolution", "evolution biology", "adaptation"),
    ("Paleontology", "Paleontology", "paleontology", "ancient ecosystems"),
    ("Ecology", "Ecology", "ecosystem science", "food webs"),
    ("Game theory", "Game theory", "game theory", "cooperation incentives"),
    ("Behavioral economics", "Behavioral economics", "behavioral economics", "decision biases"),
    ("Financial markets", "Financial market", "financial market mechanics", "order books"),
    ("Economic history", "Economic history", "economic history", "trade networks"),
    ("Ancient cities", "Ancient history", "ancient cities history", "urban growth"),
    ("Mathematics", "Mathematics", "visual mathematics", "geometric patterns"),
    ("Algorithms", "Algorithm", "computer science algorithms", "sorting and searching"),
    ("Materials science", "Materials science", "materials science", "crystal structures"),
    ("Robotics", "Robotics", "robotics engineering", "robot motion"),
    ("Manufacturing", "Manufacturing", "manufacturing process", "assembly lines"),
    ("Renewable energy", "Renewable energy", "renewable energy systems", "energy balancing"),
    ("Mapping", "Cartography", "map geography", "map projections"),
    ("Epidemiology", "Epidemiology", "epidemiology concepts", "population model dynamics"),
    ("Information theory", "Information theory", "information theory", "compression"),
    ("Consumer psychology", "Consumer behaviour", "consumer psychology", "choice architecture"),
    ("Language evolution", "Historical linguistics", "language evolution", "sound changes"),
    ("Evolution of games", "Game studies", "game design history", "rules and incentives"),
    ("Food chemistry", "Food chemistry", "food chemistry", "cooking reactions"),
    ("Optics", "Optics", "optics physics", "light paths"),
    ("Acoustics", "Acoustics", "sound physics", "resonance"),
    ("Cryptography", "Cryptography", "cryptography explained", "encryption principles"),
    ("Animal navigation", "Animal navigation", "animal navigation", "migration cues"),
]
FORMATS = [
    (
        "visual-explainer",
        "visual explanation",
        "Custom animation reveals invisible mechanisms.",
        "Explain {m} with an original annotated animation.",
    ),
    (
        "simulation",
        "simulation explained",
        "Code-driven experiments create original repeatable visuals.",
        "Compare two explicitly simplified scenarios for {m}.",
    ),
    (
        "system-journey",
        "how it works",
        "Procedural cross-sections reveal inaccessible interiors.",
        "Follow one input through {m}.",
    ),
    (
        "counterfactual",
        "what if",
        "Transparent scenario design creates novel comparisons.",
        "Show a plausible counterfactual about {m}, labeled speculation.",
    ),
    (
        "visual-mystery",
        "mystery explained",
        "Question-led scripts and visual reveals can outperform generic narration.",
        "Open with a puzzle about {m}, then resolve it with evidence.",
    ),
    (
        "data-story",
        "data visualization",
        "Original datasets and charts support a distinctive story.",
        "Find a documented dataset and tell a story about {m}.",
    ),
]


def seed_catalog():
    result = []
    for subject, article, q, m in SUBJECTS:
        for fmt, suffix, adv, pilot in FORMATS:
            slug = re.sub(r"[^a-z0-9]+", "-", subject.lower()).strip("-") + "-" + fmt
            result.append(
                Niche(
                    slug,
                    subject,
                    article,
                    fmt,
                    q + " " + suffix,
                    (m + " explained", q + " " + m),
                    adv,
                    pilot.format(m=m),
                )
            )
    return result


def concept_catalog():
    """The 24 curated concepts as reviewable hypotheses (format "concept", no Wikipedia article)."""
    return [
        Niche(
            "concept-" + c["id"],
            c["name"],
            "",
            "concept",
            c["query_a"],
            (c["query_b"],),
            c["premise"] + " Tools: " + c["tools"],
            c["pilot"],
            c["id"],
        )
        for c in concepts()
    ]


def full_catalog():
    return seed_catalog() + concept_catalog()
