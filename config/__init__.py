"""
Configuration module for Lead Generation & Partnership Intent Engine.
"""
from .settings import Settings
from .keywords import KEYWORD_REGISTRY, PHRASE_SUITABILITY, SEARCH_KEYWORDS

__all__ = ["Settings", "KEYWORD_REGISTRY", "PHRASE_SUITABILITY", "SEARCH_KEYWORDS"]
