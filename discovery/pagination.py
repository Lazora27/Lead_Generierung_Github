"""
Shared pagination helper for discovery adapters.
Provides max-page capping, item deduplication, and no-progress loop protection.
"""
import logging
from typing import Any, Callable, Dict, List, Optional, Tuple

logger = logging.getLogger("DiscoveryPagination")


def paginate_search_results(
    *,
    limit: int,
    max_page_size: int,
    max_pages: int,
    fetch_page: Callable[[int, int, int], Tuple[Optional[List[Any]], bool]],
    item_key: Optional[Callable[[Dict[str, Any]], Optional[str]]] = None,
    page_based: bool = False,
    on_truncated: Optional[Callable[[int, int, int], None]] = None,
) -> List[Dict[str, Any]]:
    """
    Collects up to `limit` unique dict items across paginated API calls.

    Stops early on rate limits, empty/malformed responses, partial pages,
    zero-progress pages (all items invalid or already seen), or `max_pages`.
    When `page_based` is True, `page_size` stays constant across requests
    (capped at `min(max_page_size, limit)`) so page-indexed APIs do not
    shift their `(page - 1) * page_size` window on the final page.
    If `on_truncated` is provided and `max_pages` truncates results before
    reaching `limit`, it is called with `(max_pages, limit, len(collected))`.
    """
    if limit <= 0:
        return []
    if max_page_size <= 0:
        raise ValueError("max_page_size must be positive")
    if max_pages <= 0:
        raise ValueError("max_pages must be positive")

    collected: List[Dict[str, Any]] = []
    seen_keys = set()
    offset = 0
    pages_fetched = 0
    stopped_early = False
    fixed_page_size: Optional[int] = min(max_page_size, limit) if page_based else None

    while len(collected) < limit and pages_fetched < max_pages:
        page_size = (
            fixed_page_size
            if fixed_page_size is not None
            else min(max_page_size, limit - len(collected))
        )
        page_num = pages_fetched + 1
        result = fetch_page(page_num, offset, page_size)
        if not isinstance(result, tuple) or len(result) != 2:
            raise TypeError(
                f"fetch_page must return a (items, rate_limited) 2-tuple, got {type(result).__name__}"
            )
        items, rate_limited = result
        pages_fetched += 1

        if rate_limited or not isinstance(items, list) or not items:
            stopped_early = True
            break

        new_count = 0
        for item in items:
            if not isinstance(item, dict):
                continue
            if item_key is not None:
                key = item_key(item)
                if key is not None:
                    if key in seen_keys:
                        continue
                    seen_keys.add(key)
            collected.append(item)
            new_count += 1

        if new_count == 0 or len(items) < page_size:
            stopped_early = True
            break
        offset += len(items)

    if not stopped_early and len(collected) < limit and pages_fetched >= max_pages:
        logger.warning(
            "Pagination reached max_pages=%d before fulfilling limit=%d (collected=%d).",
            max_pages,
            limit,
            len(collected),
        )
        if on_truncated is not None:
            on_truncated(max_pages, limit, len(collected))

    return collected[:limit]
