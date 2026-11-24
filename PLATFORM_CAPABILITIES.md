# Platform Capability Matrix & Access Compliance

The **Omni Creator Intelligence Engine** enforces strict adherence to platform terms of service, zero mandatory costs, and zero authentication bypassing. 

This document defines the operational capability status across all evaluated platforms, separating directly accessible open APIs from restricted, walled-garden ecosystems.

---

## 1. Multi-Platform Capability Matrix

| Platform | Category | Access Status | Discovery Mechanism | Auth Required? | Rate Limits & Limits |
| :--- | :--- | :--- | :--- | :---: | :--- |
| **YouTube** | Content Creator | 🟢 **OPERATIONAL** | `yt-dlp` Flat-Playlist Search (`ytsearch`) | ❌ No | Jitter 2.0–4.0s (Polite crawling) |
| **Substack** | Newsletter | 🟢 **OPERATIONAL** | Official Public Search Endpoint (`/api/v1/publication/search`) | ❌ No | Max 100 per page |
| **Apple Podcasts** | Audio / Media | 🟢 **OPERATIONAL** | iTunes Search API + XML Feed parsing (`<itunes:email>`) | ❌ No | Max 200 per query, unrestricted |
| **Telegram** | Community / Channel | 🟢 **OPERATIONAL** | Public Channel Web Preview (`https://t.me/s/{channel}`) | ❌ No | Standard HTTP limits |
| **Bluesky** | Microblogging | 🟢 **OPERATIONAL** | Open AT Protocol Public Endpoint (`app.bsky.actor.searchActors`) | ❌ No | Official open federation |
| **GitHub** | Quant / Algo Traders | 🟢 **OPERATIONAL** | Official Public REST API (`/search/repositories`, `/search/users`) | ❌ No | 10 req/min unauthenticated |
| **Discord** | Community | 🟡 **PARTIAL** | Official Public Invite Inspection (`/api/v9/invites/{code}?with_counts=true`) | ❌ No | Invite metadata & member counts |
| **Reddit** | Community / Forums | 🟡 **PARTIAL** | Public endpoints (`about.json` & search) with custom User-Agent | ❌ No | 403 on standard requests; fallback via RSS |
| **Whop** | Paid Community | 🔵 **NETWORK_LINKED**| Discovered via YouTube/Twitter/Substack recursive bio links | ❌ No | Public marketplace listing discovery |
| **Skool** | Community / Academy| 🔵 **NETWORK_LINKED**| Discovered via YouTube/Twitter/Substack recursive bio links | ❌ No | Public community page inspection |
| **TradingView** | Trader / Analyst | 🟡 **PARTIAL** | Public author profile pages (`/u/{author}/`) & public scripts | ❌ No | Public HTML metadata |
| **MQL5** | EA / Bot Developers| 🟡 **PARTIAL** | Public code base & freelance profile pages | ❌ No | Public HTML metadata |
| **Forex Factory** | Trading Community | 🟡 **PARTIAL** | Public threads and calendar profile links | ❌ No | Standard web crawling limits |
| **Financial Blogs**| Web Publications | 🟢 **OPERATIONAL** | Sitemaps, RSS feeds, and targeted search queries | ❌ No | Fully open web standard |
| **Public Websites** | Site Owners | 🟢 **OPERATIONAL** | Root domain analysis, Impressum parsing, and contact pages | ❌ No | Fully open web standard |
| **Instagram** | Social Media | 🔴 **RESTRICTED** | **Network Discovery Only** (Extracted from linked YT/Podcast profiles) | ⚠️ Yes | Severe login walls & CAPTCHAs |
| **TikTok** | Short Form Video | 🔴 **RESTRICTED** | **Network Discovery Only** (Extracted from linked YT/Podcast profiles) | ⚠️ Yes | Strict bot blocking |
| **Facebook Pages** | Social Pages | 🔴 **RESTRICTED** | **Network Discovery Only** (Extracted from external bio links) | ⚠️ Yes | Mandatory login walls |
| **Facebook Groups**| Private Community | 🔴 **RESTRICTED** | Manual entry / External link reference | ⚠️ Yes | Closed group access control |
| **LinkedIn** | Professional | 🔴 **RESTRICTED** | Google dorks / External link references | ⚠️ Yes | Aggressive anti-scraping walls |
| **X / Twitter** | Microblogging | 🔴 **RESTRICTED** | **Network Discovery Only** (Extracted from YT descriptions) | ⚠️ Yes | Strict paywalled API ($100+/mo) |
| **Pinterest** | Visual Pins | ⚪ **UNTESTED** | N/A (Low density for direct prop trading) | N/A | Lower priority |

---

## 2. Access Compliance Rules

1. **Zero Authentication Bypass**:
   The engine does **not** attempt to bypass paywalls, login gates, CAPTCHAs, or token requirements.
2. **Recursive Cross-Platform Linking**:
   For restricted platforms (e.g. Instagram, TikTok, X, Discord), profiles are discovered **organically** via links published voluntarily by the creator on their open YouTube channel, Substack, or podcast website.
3. **Contact Provenance & Verification**:
   - RFC 5322 regex validates syntax only.
   - Hosting platform feed owners (Anchor, Spotify, Riverside) are explicitly tagged as `TECHNICAL_FEED_OWNER` and excluded from partnership outreach.
   - Intent scores do not grant outreach authorization (`outreach_approved = False`).
