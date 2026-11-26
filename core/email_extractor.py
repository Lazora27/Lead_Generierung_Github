"""
Robust Email Extraction and Verification Module.
Filters out false positives, npm version strings, image assets and non-business test emails.
"""
import re
from typing import List, Optional, Tuple


EMAIL_REGEX = re.compile(
    r"""(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b"""
)

# Matches an npm/package scope immediately preceding a candidate (e.g. @scope/pkg@latest.io)
_PACKAGE_SCOPE_PREFIX_REGEX = re.compile(r'@[A-Za-z0-9._-]+/$')

# Common false positives & library version strings
FORBIDDEN_PATTERNS = [
    r'@[\^~]',                        # semver range prefix (e.g. pkg@^1.2.3, pkg@~1.2.3)
    r'\.(png|jpg|jpeg|gif|svg|webp)$',# image / asset file extensions
]

FORBIDDEN_DOMAINS = {
    'example.com', 'example.org', 'example.net', 'example.edu', 'example.de',
    'test.com', 'test.org', 'test.net', 'test.de',
    'domain.com', 'yourdomain.com', 'yourname.com', 'email.com',
    'sample.com', 'placeholder.com', 'fake.com', 'dummy.com',
    'localhost', 'localhost.localdomain',
}

INVALID_TLDS = {
    'png', 'jpg', 'jpeg', 'gif', 'svg', 'webp', 'ico', 'bmp', 'tiff', 'avif',
    'css', 'js', 'jsx', 'ts', 'tsx', 'mjs', 'cjs', 'json', 'yaml', 'yml',
    'toml', 'map', 'woff', 'woff2', 'ttf', 'eot', 'lock', 'pyc', 'wasm',
    'rc', 'beta', 'alpha', 'txt', 'md', 'xml', 'html', 'htm', 'exe', 'zip',
    'pdf', 'log', 'tmp', 'bak', 'py', 'php', 'sh',
    'local', 'localhost', 'localdomain', 'internal', 'invalid', 'example',
    'test', 'lan', 'home', 'corp', 'arpa',
}

# Blacklisted local parts
FORBIDDEN_LOCAL_PARTS = {
    'john.doe', 'jane.doe', 'test', 'username', 'name', 'yourname',
    'user', 'placeholder', 'dummy', 'fake',
    'noreply', 'no-reply', 'donotreply', 'do-not-reply',
    'root', 'postmaster', 'mailer-daemon',
    'sentry', 'git', 'webpack', 'npm',
}

# High-intent partnership email prefixes (ordered by priority)
COOP_PRIORITY_PREFIXES = [
    'partnerships', 'partnership', 'collab', 'collaboration',
    'collaborations', 'sponsor', 'sponsorship', 'sponsorships',
]

SECONDARY_BUSINESS_PREFIXES = [
    'business', 'creator', 'media', 'inquiries', 'inquiry',
    'contact', 'hello', 'management', 'info',
]

FREE_EMAIL_DOMAINS = {'gmail.com', 'outlook.com', 'yahoo.com', 'hotmail.com'}


def is_valid_business_email(email: str) -> bool:
    """
    Checks if an email looks like a genuine creator or business email.
    """
    if not isinstance(email, str) or not email or len(email) < 6:
        return False

    email_clean = email.strip().lower()

    if any(ch in email_clean for ch in ('/', '^', '~', '..')):
        return False

    # Must match general regex completely
    if not EMAIL_REGEX.fullmatch(email_clean):
        return False

    # Check forbidden patterns
    for pat in FORBIDDEN_PATTERNS:
        if re.search(pat, email_clean):
            return False

    local_part, _, domain = email_clean.partition('@')

    if local_part in FORBIDDEN_LOCAL_PARTS:
        return False

    if domain in FORBIDDEN_DOMAINS or any(domain.endswith('.' + d) for d in FORBIDDEN_DOMAINS):
        return False

    labels = domain.split('.')
    if len(labels) < 2 or any(not lbl or lbl.startswith('-') or lbl.endswith('-') for lbl in labels):
        return False

    # Reject version-like domains where all non-TLD labels are purely numeric (e.g. pkg@2.0.dev, react@18.2.0.dev)
    # while allowing legitimate single-label numeric domains (info@123.com) or numeric subdomains (collab@2024.creator.com).
    if len(labels) >= 3 and all(lbl.isdigit() for lbl in labels[:-1]):
        return False

    # TLD plausibility: alphabetic or valid punycode, 2..24 chars, not asset/reserved
    tld = labels[-1]
    if len(tld) < 2 or len(tld) > 24 or tld in INVALID_TLDS:
        return False

    is_punycode = tld.isascii() and tld.startswith('xn--') and len(tld) > 4 and tld[4:].isalnum()
    if not ((tld.isascii() and tld.isalpha()) or is_punycode):
        return False

    return True


def extract_clean_emails(text: str) -> List[str]:
    """
    Extracts all valid business emails from text, deduped and ordered by priority.
    Priority:
    1. Cooperation/partnership/sponsor prefixes (partnerships@, partnership@, collab@, collaboration@, sponsor@)
    2. Secondary business/contact/info prefixes (business@, contact@, info@, ...)
    3. Other valid custom-domain emails
    4. Valid free-mail accounts (gmail, outlook, yahoo, hotmail)
    """
    if not text:
        return []

    valid_emails = set()

    for match in EMAIL_REGEX.finditer(text):
        if _PACKAGE_SCOPE_PREFIX_REGEX.search(text[:match.start()]):
            continue
        cleaned = match.group(0).strip(".,;:()<>[]\"' ")
        if is_valid_business_email(cleaned):
            valid_emails.add(cleaned.lower())

    def _prefix_rank(local_part: str, prefixes: List[str]) -> Optional[int]:
        tokens = set(re.split(r'[._+-]+', local_part))
        for idx, prefix in enumerate(prefixes):
            if prefix in tokens:
                return idx
        return None

    # Sort by priority
    def sort_key(em: str) -> Tuple[int, int, int, int, str]:
        local_part, _, domain = em.partition('@')
        is_free = 1 if (domain in FREE_EMAIL_DOMAINS or any(domain.endswith('.' + f) for f in FREE_EMAIL_DOMAINS)) else 0

        coop_rank = _prefix_rank(local_part, COOP_PRIORITY_PREFIXES)
        if coop_rank is not None:
            return (0, coop_rank, is_free, len(em), em)

        secondary_rank = _prefix_rank(local_part, SECONDARY_BUSINESS_PREFIXES)
        if secondary_rank is not None:
            return (1, secondary_rank, is_free, len(em), em)

        tier = 3 if is_free else 2
        return (tier, 0, is_free, len(em), em)

    return sorted(list(valid_emails), key=sort_key)


# Aliases
extract_emails = extract_clean_emails

def clean_email(email: Optional[str]) -> Optional[str]:
    if not email:
        return None
    cleaned = email.strip(".,;:()<>[]\"' ").lower()
    return cleaned if is_valid_business_email(cleaned) else None
