SLA_MINUTES = {"Critical": 10, "High": 60, "Medium": 1440, "Low": 4320}
LEVELS = ["Low", "Medium", "High", "Critical"]

CATEGORIES = {
    "fire":        {"label": "🔥 Fire", "departments": ["Fire"], "priority": "Critical",
                    "keywords": ["fire", "burning", "आग"]},
    "accident":    {"label": "🚗 Accident", "departments": ["Police", "Health", "Fire"], "priority": "Critical",
                    "keywords": ["accident", "crash", "अपघात"]},
    "building":    {"label": "🏗️ Building Collapse", "departments": ["Fire", "Police", "Health", "Municipality"],
                    "priority": "Critical", "keywords": ["collapse", "कोसळ"]},
    "flood":       {"label": "🌊 Flood", "departments": ["Disaster Management", "Police", "Health", "Municipality"],
                    "priority": "Critical", "keywords": ["flood", "पूर आला", "पुराचे पाणी"]},
    "landslide":   {"label": "⛰️ Landslide", "departments": ["Disaster Management", "Municipality"], "priority": "High",
                    "keywords": ["landslide", "दरड"]},
    "medical":     {"label": "🏥 Medical", "departments": ["Health"], "priority": "Critical",
                    "keywords": ["medical", "ambulance", "heart attack", "रुग्णवाहिका"]},
    "wildlife":    {"label": "🐆 Wildlife", "departments": ["Forest"], "priority": "High",
                    "keywords": ["leopard", "tiger", "snake", "wild animal", "बिबट्या", "वाघ", "साप"]},
    "crime":       {"label": "🚨 Crime", "departments": ["Police"], "priority": "High",
                    "keywords": ["theft", "robbery", "stolen", "चोरी", "दरोडा"]},
    "water":       {"label": "🚰 Water / Pipeline", "departments": ["Municipality"], "priority": "High",
                    "keywords": ["pipeline", "pipe burst", "water leak", "पाईपलाईन", "पाणी गळती"]},
    "electricity": {"label": "⚡ Electricity", "departments": ["Electricity"], "priority": "High",
                    "keywords": ["electric pole", "wire", "power cut", "वीज", "खांब"]},
    "tree":        {"label": "🌳 Tree Fall", "departments": ["Municipality"], "priority": "Medium",
                    "keywords": ["fallen tree", "tree fell", "झाड"]},
    "road":        {"label": "🛣️ Road Damage", "departments": ["Municipality"], "priority": "Medium",
                    "keywords": ["pothole", "road damage", "खड्डा", "रस्ता"]},
    "sanitation":  {"label": "🗑️ Sanitation", "departments": ["Municipality"], "priority": "Low",
                    "keywords": ["garbage", "sewage", "drain", "कचरा", "गटार"]},
    "streetlight": {"label": "💡 Street Light", "departments": ["Electricity"], "priority": "Low",
                    "keywords": ["street light", "streetlight", "दिवा बंद"]},
    "other":       {"label": "📦 Other", "departments": ["Municipality"], "priority": "Low", "keywords": []},
}

DEPARTMENTS = ["Fire", "Police", "Health", "Forest", "Municipality", "Electricity", "Disaster Management"]

STATUS_FLOW = ["Pending", "Accepted", "Team Assigned", "Dispatched", "On Site", "Resolved"]


def classify_text(text):
    t = text.lower()
    for key, c in CATEGORIES.items():
        if any(k.lower() in t for k in c["keywords"]):
            return key
    return None


def compute_priority(category, injured=False, near_sensitive=False):
    level = LEVELS.index(CATEGORIES.get(category, CATEGORIES["other"])["priority"])
    if near_sensitive:
        level = min(level + 1, 3)
    if injured:
        level = 3
    return LEVELS[level]