# fetcher/utils/cleaner.py
import re

def parse_hackathon_text(raw_text: str) -> dict:
    """
    Cleans and structures a single hackathon's raw_data into readable fields.
    """
    # Normalize
    text = raw_text.replace("\\n", "\n").strip()
    lines = [l.strip() for l in text.split("\n") if l.strip()]
    
    joined = "\n".join(lines)

    # Extract key info using regex / keyword hints
    title = None
    tagline = None
    prize = None
    participants = None
    location = None
    deadline = None
    host = None
    categories = None
    description = None

    # --- Title ---
    # Usually line containing keywords like "Hackathon" or uppercased words
    for l in lines:
        if re.search(r'hackathon|challenge|build|project|code', l, re.I):
            title = l.strip()
            break

    # --- Prize ---
    m = re.search(r'\$[0-9,]+(?:\s?(?:in cash|in prizes)?)', joined, re.I)
    if m: prize = m.group().strip()

    # --- Participants ---
    m = re.search(r'([0-9,]+)\s+participants', joined, re.I)
    if m: participants = m.group(1).replace(',', '').strip()

    # --- Deadline / Date ---
    m = re.search(r'(\d{1,2}\s\w+\s\d{4}\s?@?.*GMT[+-]?\d*)', joined, re.I)
    if m: deadline = m.group(1).strip()

    # --- Location ---
    if re.search(r'\bOnline\b', joined, re.I):
        location = "Online"
    elif re.search(r'\bOnsite\b', joined, re.I):
        location = "Onsite"
    else:
        m = re.search(r'\b[A-Z][a-z]+,\s?[A-Z]{2}\b', joined)
        if m: location = m.group()

    # --- Host / Organizer ---
    m = re.search(r'\n([A-Z0-9]{3,})\nBlockchain|Web3|Cloud|AI', joined)
    if not m:
        # fallback: last all-caps line before paragraph
        caps_lines = [l for l in lines if l.isupper() and len(l) < 30]
        if caps_lines:
            host = caps_lines[-1]

    # --- Categories ---
    m = re.search(r'(Blockchain|AI|Web|Beginner Friendly|Machine Learning|Data|IoT|Cloud|Mobile)', joined, re.I)
    if m: categories = m.group()

    # --- Tagline (short one after title) ---
    if title:
        idx = lines.index(title)
        if idx + 1 < len(lines):
            tagline = lines[idx + 1]

    # --- Description ---
    desc_start = 0
    for i, l in enumerate(lines):
        if "BRING" in l or "ABOUT" in l or "description" in l.lower():
            desc_start = i
            break
    description = "\n".join(lines[desc_start:]) if desc_start else None

    return {
        "title": title,
        "tagline": tagline,
        "participants": participants,
        "deadline": deadline,
        "location": location,
        "prize": prize,
        "host": host,
        "categories": categories,
        "description": description,
        "raw_data": raw_text
    }
