"""
Robust Email Extraction and Verification Module.
Filters out false positives, npm version strings, image assets and non-business test emails.
"""
import re
from typing import List, Optional, Tuple


EMAIL_REGEX = re.compile(
    r"""(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b"""
)

# Common false positives & library version strings
FORBIDDEN_PATTERNS = [
    r'@\d+\.\d+',                     # npm / library version string (e.g. aos@2.3.1)
    r'\.(png|jpg|jpeg|gif|svg|webp)$',# file extensions
    r'example\.com$',
    r'test\.com$',
    r'domain\.com$',
    r'yourname\.com$',
    r'email\.com$',
    r'sample\.com$',
]

# Blacklisted local parts
FORBIDDEN_LOCAL_PARTS = {
    'john.doe', 'jane.doe', 'test', 'username', 'name', 'yourname',
    'admin@localhost', 'root', 'postmaster', 'mailer-daemon',
    'sentry', 'git', 'webpack', 'npm', 'analytics-consent-wrapper-onetrust'
}

# High-intent partnership email prefixes
PREFERRED_PREFIXES = [
    'partnership', 'partnerships', 'collab', 'collaborations',
    'business', 'sponsor', 'sponsorships', 'creator', 'media',
    'inquiries', 'inquiry', 'contact', 'hello', 'management'
]


def is_valid_business_email(email: str) -> bool:
    """
    Checks if an email looks like a genuine creator or business email.
    """
    if not email or len(email) < 6:
        return False
        
    email_clean = email.strip().lower()
    
    # Must match general regex
    if not EMAIL_REGEX.match(email_clean):
        return False
        
    # Check forbidden patterns
    for pat in FORBIDDEN_PATTERNS:
        if re.search(pat, email_clean):
            return False
            
    local_part, _, domain = email_clean.partition('@')
    
    if local_part in FORBIDDEN_LOCAL_PARTS:
        return False
        
    if len(domain.split('.')) < 2:
        return False
        
    # TLD must not be purely numeric or weird
    tld = domain.split('.')[-1]
    if tld.isdigit() or len(tld) < 2:
        return False
        
    return True


def extract_clean_emails(text: str) -> List[str]:
    """
    Extracts all valid business emails from text, deduped and ordered by priority.
    Priority:
    1. Emails with partnership/collab/business in the local part
    2. Other valid custom-domain emails
    3. Valid free-mail accounts (gmail, outlook)
    """
    if not text:
        return []
        
    raw_matches = EMAIL_REGEX.findall(text)
    valid_emails = set()
    
    for match in raw_matches:
        cleaned = match.strip(".,;:()<>[]\"' ")
        if is_valid_business_email(cleaned):
            valid_emails.add(cleaned.lower())
            
    # Sort by priority
    def sort_key(em: str) -> Tuple[int, int]:
        local_part, _, domain = em.partition('@')
        is_pref = any(p in local_part for p in PREFERRED_PREFIXES)
        is_free = any(f in domain for f in ['gmail.com', 'outlook.com', 'yahoo.com', 'hotmail.com'])
        # High preference = 0, custom domain = 1, freemail = 2
        tier = 0 if is_pref else (2 if is_free else 1)
        return (tier, len(em))

    return sorted(list(valid_emails), key=sort_key)


# Aliases
extract_emails = extract_clean_emails

def clean_email(email: Optional[str]) -> Optional[str]:
    if not email:
        return None
    cleaned = email.strip(".,;:()<>[]\"' ").lower()
    return cleaned if is_valid_business_email(cleaned) else None
