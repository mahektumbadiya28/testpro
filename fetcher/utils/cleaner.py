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
    # Usually a line containing keywords, but skip generic header/nav buttons
    SKIP_WORDS = r'login|sign up|register|join|share|fb-icon|tw-icon|linked-in|subscribe|cookies|host a hackathon|resources|my projects|overview'
    
    # We skip the first few lines which are usually navigation (Join/Host/Login)
    # The title usually follows navigation markers like "Feedback Survey" or "Participants"
    nav_end_idx = 0
    for i, l in enumerate(lines[:30]):
        if re.search(r'Feedback Survey|Sign up|Log in|Updates|Discussions', l, re.I):
            nav_end_idx = i + 1

    candidate_lines = lines[nav_end_idx:nav_end_idx + 20]
    for l in candidate_lines:
        cleaned_l = l.strip()
        if len(cleaned_l) < 4: continue
        if re.search(SKIP_WORDS, cleaned_l, re.I): continue
        
        # Look for hackathon indicators
        if re.search(r'hackathon|challenge|build|project|code|thriving|world|global|innovation|ai|app', cleaned_l, re.I):
            title = cleaned_l
            break
    
    # If still no title, fallback to first non-empty line after nav
    if not title and len(lines) > nav_end_idx:
        title = lines[nav_end_idx]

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
