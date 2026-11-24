"""
Settings and scoring weights configuration according to German UWG (§ 7 Abs. 2 Nr. 2 UWG) compliance model.
"""
from pathlib import Path
from pydantic import BaseModel, Field


class ScoringWeights(BaseModel):
    """
    Max points per criteria as legally specified:
    - Ausdrückliche Einladung zu Kooperationen: max 25
    - Ausdrückliche Einladung zur Kontaktaufnahme per E-Mail: max 25
    - Interesse an Content-Partnerschaften: max 20
    - Interesse an Research und Daten: max 15
    - Passende thematische Zielgruppe (Trading, Finance, B2B): max 10
    - Aktualität der Kooperationseinladung: max 5
    Total: 100
    """
    explicit_partnership_invitation: int = 25
    explicit_email_invitation: int = 25
    content_partnership_interest: int = 20
    research_and_data_interest: int = 15
    niche_relevance: int = 10
    recency_bonus: int = 5

    @property
    def total_max_score(self) -> int:
        return (
            self.explicit_partnership_invitation
            + self.explicit_email_invitation
            + self.content_partnership_interest
            + self.research_and_data_interest
            + self.niche_relevance
            + self.recency_bonus
        )


class ScoreThresholds(BaseModel):
    """
    Thresholds to categorize into Green, Yellow, Red legal tiers.
    """
    green_min_score: int = 65  # Clear, concrete invitation to collaborate via email
    yellow_min_score: int = 35 # General business inquiries or broader collaborations
    # Anything below yellow_min_score or with negative flags is RED


class Settings(BaseModel):
    project_root: Path = Field(default_factory=lambda: Path(__file__).resolve().parent.parent)
    data_dir: Path = Field(default_factory=lambda: Path(__file__).resolve().parent.parent / "data")
    exports_dir: Path = Field(default_factory=lambda: Path(__file__).resolve().parent.parent / "exports")
    database_path: Path = Field(default_factory=lambda: Path(__file__).resolve().parent.parent / "data" / "leads_intent.db")
    
    scoring_weights: ScoringWeights = Field(default_factory=ScoringWeights)
    thresholds: ScoreThresholds = Field(default_factory=ScoreThresholds)

    user_agent: str = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    request_timeout_seconds: int = 12

    def ensure_directories(self):
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.exports_dir.mkdir(parents=True, exist_ok=True)


default_settings = Settings()
default_settings.ensure_directories()
