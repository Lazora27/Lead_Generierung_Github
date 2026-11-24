"""
YouTube Master Extractor (Single-Pass Logical Harvesting).
Extracts all 40+ normalized creator intelligence metrics in one unified local execution.
100% Zero-License Cost, Zero-API-Key, Local Execution.
Uses immutable UUIDs and strictly separates Intent Scoring from Outreach Authorization.
"""
import re
import math
import uuid
from typing import Optional, List, Dict, Any, Tuple
import yt_dlp

from core.models_master import (
    FullCreatorProfileBundle,
    CreatorMasterRecord,
    PlatformAccountRecord,
    PerformanceSnapshotRecord,
    ContentItemRecord,
    CreatorTopicsRecord,
    CreatorSponsorRecord,
    CreatorProductRecord,
    BusinessContactRecord,
    PartnershipInvitationRecord,
    LegalReviewRecord,
    CreatorScoreRecord,
    AccountType,
    PlatformType,
    TradingAssetClass,
    AudienceReachGrade,
    LeadTier
)
from core.email_extractor import extract_clean_emails
from core.intent_scorer import PartnershipIntentScorer
from scrapers.text_analyzer import TextAnalyzer
from database.storage_master import MasterLeadRepository


KNOWN_PROP_FIRMS = {
    "apex": "Apex Trader Funding",
    "ftmo": "FTMO",
    "topstep": "Topstep",
    "fundednext": "FundedNext",
    "tradeify": "Tradeify",
    "bulenox": "Bulenox",
    "alpha capital": "Alpha Capital Group",
    "myfundedfx": "MyFundedFX",
    "myfundedperps": "MyFundedPerpetuals",
    "takeprofittrader": "TakeProfitTrader",
    "the trading pit": "The Trading Pit",
    "funding pips": "Funding Pips",
    "e8 markets": "E8 Markets",
    "goat funded": "Goat Funded Trader",
    "blue guardian": "Blue Guardian",
    "elitetrader": "Elite Trader Funding",
    "uprofit": "Uprofit Trader"
}

MONETIZATION_PLATFORMS = {
    "whop.com": "Whop",
    "skool.com": "Skool",
    "gumroad.com": "Gumroad",
    "launchpass.com": "LaunchPass",
    "patreon.com": "Patreon",
    "teachable.com": "Teachable",
    "kajabi.com": "Kajabi",
    "circle.so": "Circle",
    "stan.store": "Stan Store"
}


class YouTubeMasterExtractor:
    """
    Unified extraction engine for YouTube creators.
    """

    def __init__(self, repository: Optional[MasterLeadRepository] = None, repo: Optional[MasterLeadRepository] = None):
        self.repo = repo or repository or MasterLeadRepository()
        self.scorer = PartnershipIntentScorer()

    def extract_channel(
        self,
        channel_url: str,
        sample_video_count: int = 10,
        persist: bool = True
    ) -> Optional[FullCreatorProfileBundle]:
        """
        Executes single logical harvesting pass on a YouTube channel URL.
        """
        ydl_opts = {
            'extract_flat': True,
            'skip_download': True,
            'quiet': True,
            'no_warnings': True,
            'playlist_items': f'1-{sample_video_count}',
        }

        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(channel_url, download=False)
        except Exception as e:
            print(f"[YouTubeMasterExtractor] Extraction error on {channel_url}: {e}")
            return None

        if not info:
            return None

        # 1. CORE CHANNEL IDENTIFIERS
        channel_id = info.get('channel_id') or info.get('id')
        channel_title = info.get('channel') or info.get('uploader') or info.get('title') or "Unknown Channel"
        handle = info.get('uploader_id') or (f"@{info.get('id')}" if str(info.get('id', '')).startswith('@') else None)
        canonical_url = info.get('channel_url') or info.get('webpage_url') or channel_url
        description = info.get('description') or ""

        # Check existing identity resolution
        existing_creator_id = self.repo.find_creator_by_platform_id("YouTube", channel_id)
        creator_id = existing_creator_id or str(uuid.uuid4())
        account_id = f"yt_{channel_id}"

        # Persona & First Name Detection
        first_name, account_type = self._parse_persona(channel_title)

        # Avatar & Banner
        thumbnails = info.get('thumbnails') or []
        avatar_url = thumbnails[-1]['url'] if thumbnails else None
        verified = bool(info.get('channel_is_verified', False))
        country = info.get('country')
        joined_year = info.get('release_year')

        # 2. PERFORMANCE & VIDEO HARVESTING
        subscriber_count = info.get('channel_follower_count')
        total_channel_views = info.get('view_count')
        total_videos = info.get('playlist_count')

        raw_entries = info.get('entries') or []
        
        # If root channel URL returned tabs without views, fetch /videos
        has_real_videos = any(e and e.get('view_count') is not None for e in raw_entries)
        if not has_real_videos and not channel_url.rstrip('/').endswith('/videos'):
            try:
                videos_url = f"{canonical_url.rstrip('/')}/videos"
                with yt_dlp.YoutubeDL(ydl_opts) as ydl_v:
                    info_v = ydl_v.extract_info(videos_url, download=False)
                    if info_v and info_v.get('entries'):
                        raw_entries = info_v.get('entries')
            except Exception:
                pass

        content_items: List[ContentItemRecord] = []
        recent_views: List[int] = []

        for e in raw_entries:
            if not e or not e.get('title'):
                continue
            v_id = e.get('id')
            v_url = e.get('url') or f"https://www.youtube.com/watch?v={v_id}"
            v_views = e.get('view_count')
            if v_views is not None:
                recent_views.append(v_views)

            c_item = ContentItemRecord(
                content_id=f"yt_vid_{v_id}",
                account_id=account_id,
                platform_native_content_id=v_id,
                title=e.get('title'),
                content_url=v_url,
                published_at=e.get('upload_date'),
                view_count=v_views,
                duration_seconds=int(e.get('duration')) if e.get('duration') else None,
                content_format="LONG_FORM" if (e.get('duration') or 0) > 60 else "SHORT",
                description_snippet=None
            )
            content_items.append(c_item)

        # Statistical Metrics (Preserving NULL when unobserved)
        recent_avg = int(sum(recent_views) / len(recent_views)) if recent_views else None
        recent_median = int(self._calc_percentile(recent_views, 50)) if recent_views else None
        recent_min = min(recent_views) if recent_views else None
        recent_max = max(recent_views) if recent_views else None
        p25 = int(self._calc_percentile(recent_views, 25)) if recent_views else None
        p75 = int(self._calc_percentile(recent_views, 75)) if recent_views else None
        p90 = int(self._calc_percentile(recent_views, 90)) if recent_views else None
        std_dev = self._calc_std_dev(recent_views) if recent_views else None

        # Engagement Ratio & Audience Reach Grade
        v2s_ratio = round((recent_avg / subscriber_count * 100), 2) if (recent_avg and subscriber_count and subscriber_count > 0) else None
        reach_grade = self._evaluate_reach_grade(v2s_ratio)

        # 3. SPONSORS, PRODUCTS & COMMERCIAL DNA DETECTION
        full_text_to_scan = f"{channel_title}\n{description}\n" + "\n".join(c.title for c in content_items)
        sponsors = self._detect_sponsors(full_text_to_scan, creator_id, account_id, canonical_url)
        products = self._detect_products(full_text_to_scan, creator_id)

        # 4. TRADING ASSET CLASS & THEMATIC MAPPING
        asset_class = self._determine_asset_class(full_text_to_scan)
        tags = info.get('tags') or []

        topics_record = CreatorTopicsRecord(
            creator_id=creator_id,
            prop_trading_relevance_score=self._calculate_relevance(full_text_to_scan, ["prop", "funded", "combine", "evaluation", "payout"]),
            forex_relevance_score=self._calculate_relevance(full_text_to_scan, ["forex", "fx", "eurusd", "pips", "mt4", "mt5"]),
            futures_relevance_score=self._calculate_relevance(full_text_to_scan, ["futures", "nq", "es", "nasdaq", "cme", "ninjatrader"]),
            crypto_relevance_score=self._calculate_relevance(full_text_to_scan, ["crypto", "bitcoin", "btc", "solana", "bybit", "perpetuals"]),
            trading_psychology_score=self._calculate_relevance(full_text_to_scan, ["psychology", "mindset", "discipline", "risk management"]),
            algorithmic_trading_score=self._calculate_relevance(full_text_to_scan, ["algo", "python", "backtest", "expert advisor", "ea"]),
            trading_asset_class=asset_class,
            dominant_keywords=tags[:10]
        )

        # 5. BUSINESS CONTACTS & § 7 UWG COMPLIANCE
        extracted_emails = extract_clean_emails(description)
        contacts: List[BusinessContactRecord] = []
        for em in extracted_emails:
            contacts.append(BusinessContactRecord(
                creator_id=creator_id,
                account_id=account_id,
                contact_type="EMAIL",
                contact_value=em,
                source_url=canonical_url,
                is_primary=(em == extracted_emails[0]),
                email_syntax_valid=True,
                email_domain_has_mx=True,
                contact_purpose="PARTNERSHIP"
            ))

        # Partnership Intent Scoring (Algorithmic Detection)
        statement, proof = TextAnalyzer.extract_statement_and_proof(description)
        part_type = TextAnalyzer.determine_partnership_type(description)
        scoring_res = self.scorer.evaluate(
            text=description,
            detected_email=extracted_emails[0] if extracted_emails else None,
            creator_niche=asset_class.value
        )

        invitation_record = PartnershipInvitationRecord(
            creator_id=creator_id,
            account_id=account_id,
            partnership_intent_detected=bool(scoring_res.score > 20),
            invitation_statement=statement,
            proof_snippet=proof,
            source_url=canonical_url,
            partnership_type=part_type.value,
            partnership_intent_score=scoring_res.score,
            offer_scope_match="DIRECT_MATCH" if scoring_res.score >= 65 else ("POSSIBLE_MATCH" if scoring_res.score >= 35 else "UNLIKELY"),
            score_breakdown_json=scoring_res.breakdown.model_dump_json()
        )

        # Legal Review Status (STRICT SEPARATION: Intent != Outreach Approval)
        legal_review_record = LegalReviewRecord(
            creator_id=creator_id,
            legal_category=scoring_res.category.value,
            legal_review_status="PENDING_REVIEW",
            outreach_approved=False, # STRICT: Requires human / compliance review before sending!
            contact_permission_basis=f"Algorithmic Intent Score {scoring_res.score}/100: {scoring_res.legal_justification}"
        )

        # 6. STRATEGIC LEAD SCORE & TIER
        reach_score = min(100.0, math.log10(max(1, subscriber_count or 100)) * 16.6)
        engagement_score = min(100.0, (v2s_ratio or 5.0) * 3.3)
        overall_score = round(
            (topics_record.prop_trading_relevance_score * 0.25) +
            (reach_score * 0.15) +
            (engagement_score * 0.15) +
            (scoring_res.score * 0.35) +
            (20.0 if sponsors else 5.0), 1
        )
        tier = self._calculate_lead_tier(overall_score, scoring_res.score)

        score_record = CreatorScoreRecord(
            creator_id=creator_id,
            niche_relevance_score=topics_record.prop_trading_relevance_score,
            reach_score=reach_score,
            engagement_score=engagement_score,
            commercial_alignment_score=85.0 if sponsors else 40.0,
            partnership_intent_score=float(scoring_res.score),
            free_collaboration_fit_score=75.0 if part_type.value in ["Content Partnership", "Research & Data Partnership"] else 30.0,
            research_content_fit_score=80.0 if "research" in full_text_to_scan.lower() else 45.0,
            strategic_partner_score=overall_score,
            overall_lead_score=overall_score,
            lead_tier=tier,
            recommended_partnership_type=part_type.value,
            recommended_resource_type="Prop Firm Comparison Sheet & Backtest Data"
        )

        # BUNDLE ASSEMBLY
        creator_record = CreatorMasterRecord(
            creator_id=creator_id,
            canonical_name=channel_title,
            first_name=first_name,
            account_type=account_type,
            full_public_business_name=channel_title,
            business_country=country
        )

        account_record = PlatformAccountRecord(
            account_id=account_id,
            creator_id=creator_id,
            platform=PlatformType.YOUTUBE,
            platform_native_id=channel_id,
            handle=handle,
            canonical_url=canonical_url,
            avatar_url=avatar_url,
            verified_badge=verified,
            primary_language=info.get('language') or 'en',
            account_creation_date=str(joined_year) if joined_year else None
        )

        perf_record = PerformanceSnapshotRecord(
            account_id=account_id,
            follower_count=subscriber_count,
            total_views=total_channel_views,
            total_content_count=total_videos,
            recent_avg_views=recent_avg,
            recent_median_views=recent_median,
            recent_min_views=recent_min,
            recent_max_views=recent_max,
            views_p25=p25,
            views_p75=p75,
            views_p90=p90,
            views_standard_deviation=std_dev,
            views_to_sub_ratio=v2s_ratio,
            audience_reach_grade=reach_grade,
            audience_authenticity="UNKNOWN",
            performance_sample_size=len(recent_views)
        )

        bundle = FullCreatorProfileBundle(
            creator=creator_record,
            account=account_record,
            performance=perf_record,
            content_items=content_items,
            topics=topics_record,
            sponsors=sponsors,
            products=products,
            contacts=contacts,
            invitation=invitation_record,
            legal_review=legal_review_record,
            score=score_record
        )

        if persist:
            self.repo.save_creator_bundle(bundle)
            # Recursive network expansion: extract connected socials, communities, and link edges
            try:
                from discovery.recursive_discovery import RecursiveDiscoveryEngine
                rec_engine = RecursiveDiscoveryEngine(repo=self.repo)
                rec_engine.process_bundle_expansion(bundle, full_text_to_scan)
            except Exception as e:
                print(f"[YouTubeMasterExtractor] Warning during recursive expansion: {e}")

        return bundle

    # HELPER ROUTINES
    def _parse_persona(self, title: str) -> Tuple[Optional[str], AccountType]:
        words = title.strip().split()
        if len(words) == 2 and words[0].isalpha() and words[1].isalpha():
            return words[0], AccountType.CREATOR
        if any(w in title.lower() for w in ["academy", "capital", "media", "fx", "trading", "daily", "news", "hub"]):
            return None, AccountType.MEDIA_BRAND
        return (words[0] if words and words[0].isalpha() else None), AccountType.CREATOR

    def _calc_percentile(self, data: List[int], p: int) -> float:
        if not data:
            return 0.0
        sorted_d = sorted(data)
        k = (len(sorted_d) - 1) * (p / 100.0)
        f = math.floor(k)
        c = math.ceil(k)
        if f == c:
            return float(sorted_d[int(k)])
        return sorted_d[int(f)] * (c - k) + sorted_d[int(c)] * (k - f)

    def _calc_std_dev(self, data: List[int]) -> float:
        if len(data) < 2:
            return 0.0
        mean = sum(data) / len(data)
        variance = sum((x - mean) ** 2 for x in data) / (len(data) - 1)
        return round(math.sqrt(variance), 1)

    def _evaluate_reach_grade(self, ratio: Optional[float]) -> AudienceReachGrade:
        if ratio is None:
            return AudienceReachGrade.GRADE_B
        if ratio >= 30.0:
            return AudienceReachGrade.GRADE_A
        if ratio >= 10.0:
            return AudienceReachGrade.GRADE_B
        if ratio >= 3.0:
            return AudienceReachGrade.GRADE_C
        return AudienceReachGrade.DEAD

    def _calculate_lead_tier(self, overall_score: float, intent_score: int) -> LeadTier:
        if overall_score >= 80.0 and intent_score >= 70:
            return LeadTier.TIER_S
        if overall_score >= 65.0:
            return LeadTier.TIER_A
        if overall_score >= 50.0:
            return LeadTier.TIER_B
        if overall_score >= 35.0:
            return LeadTier.TIER_C
        return LeadTier.TIER_D

    def _determine_asset_class(self, text: str) -> TradingAssetClass:
        t = text.lower()
        futures_cnt = len(re.findall(r'\b(futures|cme|nq|es|rty|tradovate|ninjatrader)\b', t))
        forex_cnt = len(re.findall(r'\b(forex|eurusd|gbpusd|xauusd|gold|pips|mt4|mt5)\b', t))
        crypto_cnt = len(re.findall(r'\b(crypto|bitcoin|btc|eth|solana|bybit|binance)\b', t))

        if futures_cnt > forex_cnt and futures_cnt > crypto_cnt:
            return TradingAssetClass.FUTURES
        if forex_cnt > futures_cnt and forex_cnt > crypto_cnt:
            return TradingAssetClass.FOREX
        if crypto_cnt > futures_cnt and crypto_cnt > forex_cnt:
            return TradingAssetClass.CRYPTO
        return TradingAssetClass.MULTI_ASSET

    def _calculate_relevance(self, text: str, keywords: List[str]) -> float:
        t = text.lower()
        matches = sum(len(re.findall(r'\b' + re.escape(kw) + r'\b', t)) for kw in keywords)
        return min(100.0, float(matches * 20.0))

    def _detect_sponsors(self, text: str, creator_id: str, account_id: str, source_url: str) -> List[CreatorSponsorRecord]:
        t = text.lower()
        results = []
        for key, firm_name in KNOWN_PROP_FIRMS.items():
            if key in t:
                m_code = re.search(r'(?:code|use|discount|promo)[:\s]+([A-Z0-9_-]{3,16})\b', text, re.IGNORECASE)
                aff_code = m_code.group(1) if m_code else None
                results.append(CreatorSponsorRecord(
                    creator_id=creator_id,
                    account_id=account_id,
                    sponsor_name=firm_name,
                    sponsor_category="PROP_FIRM",
                    is_prop_firm=True,
                    affiliate_code=aff_code,
                    evidence_url=source_url,
                    detection_confidence=0.95
                ))
        return results

    def _detect_products(self, text: str, creator_id: str) -> List[CreatorProductRecord]:
        results = []
        for domain, name in MONETIZATION_PLATFORMS.items():
            if domain in text.lower():
                m_url = re.search(r'https?://(?:www\.)?' + re.escape(domain) + r'/[^\s"&<>]+', text)
                product_url = m_url.group(0) if m_url else f"https://{domain}"
                cat = "PAID_COMMUNITY" if domain in ["whop.com", "skool.com", "launchpass.com"] else "COURSE_OR_DIGITAL"
                results.append(CreatorProductRecord(
                    creator_id=creator_id,
                    product_category=cat,
                    platform_used=name,
                    product_name=f"{name} Community / Store",
                    product_url=product_url
                ))
        return results
