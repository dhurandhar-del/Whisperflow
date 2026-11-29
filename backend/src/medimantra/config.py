"""Settings grouped as in docs/revamp/technical.md (application, data,
identity, models, providers, observability). Everything comes from the
environment, prefixed MM_ except OPENAI_API_KEY."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="MM_", env_file=".env", extra="ignore")

    # Application
    public_origin: str = "http://localhost:3000"
    env: str = "development"
    max_audio_bytes: int = 4 * 1024 * 1024
    max_audio_seconds: int = 30
    max_image_bytes: int = 8 * 1024 * 1024
    provider_deadline_seconds: float = 20.0
    proposal_ttl_seconds: int = 120
    speech_ttl_seconds: int = 120
    help_cancel_seconds: int = 10
    occurrence_window_days: int = 14
    overdue_grace_minutes: int = 60
    voice_enabled: bool = True

    # Data
    owner_database_url: str = "postgresql://mm_owner:mm_owner_dev@localhost:55442/medimantra"
    api_database_url: str = "postgresql://mm_api:mm_api_dev@localhost:55442/medimantra"
    worker_database_url: str = "postgresql://mm_worker:mm_worker_dev@localhost:55442/medimantra"
    retrieval_database_url: str = "postgresql://mm_retrieval:mm_retrieval_dev@localhost:55442/medimantra"
    api_pool_max: int = 10
    retrieval_pool_max: int = 4
    redis_url: str = "redis://localhost:56379/0"

    # Identity
    idp_issuer: str = "http://localhost:8000/dev-idp"
    idp_audience: str = "medimantra"
    idp_jwks_url: str = ""  # empty -> the emulator's in-process key set
    idp_emulator: bool = True
    idp_emulator_key_file: str = "/tmp/medimantra-dev-idp-key.pem"
    session_ttl_seconds: int = 30 * 24 * 3600
    cookie_secure: bool = False

    # Models
    model_provider: str = "openai"  # openai | fake
    openai_api_key: str = Field(default="", validation_alias="OPENAI_API_KEY")
    stt_model: str = "gpt-4o-transcribe"
    decision_model: str = "gpt-5.4-mini"
    vision_model: str = "gpt-5.5"
    tts_model: str = "gpt-4o-mini-tts"
    tts_voice: str = "coral"
    embedding_model: str = "text-embedding-3-small"
    embedding_provider: str = "openai"  # openai | hash

    # Providers
    providers_simulated: bool = True
    # Calls: "simulated" (demo) or "connect" (Amazon Connect; see docs/v3/amazon-connect.md).
    call_provider: str = "simulated"
    connect_region: str = "ap-southeast-1"
    connect_instance_id: str = ""
    connect_web_flow_id: str = ""  # inbound flow: announce, then transfer to $.Attributes.destination
    connect_alert_flow_id: str = ""  # outbound flow: play the help message
    connect_source_number: str = ""  # E.164 number claimed in the instance, used as caller ID
    web_calls_per_hour: int = 10
    # Twilio (call_provider = "twilio"); see docs/v3/twilio.md.
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""  # REST calls and webhook signature checks
    twilio_api_key_sid: str = ""  # signs browser Access Tokens
    twilio_api_key_secret: str = ""
    twilio_twiml_app_sid: str = ""  # its Voice URL is twilio_voice_url
    twilio_caller_id: str = ""  # a Twilio number (E.164)
    twilio_voice_url: str = ""  # exactly as set in the TwiML App, for signature checks
    # Public base URL Twilio calls back for relay calls, e.g. https://inter.collabup.co.in
    # (defaults to MM_TWILIO_VOICE_URL's origin).
    twilio_webhook_base: str = ""
    webhook_secret: str = "dev-webhook-secret-change-me"

    # Limits
    voice_turns_per_minute: int = 6
    scans_per_hour: int = 10
    sign_ins_per_minute: int = 30


@lru_cache
def settings() -> Settings:
    return Settings()
