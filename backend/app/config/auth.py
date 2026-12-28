"""Settings of the sign-in. Set them in .env as PLANTOPS_AUTH__<NAME>."""

from pydantic import BaseModel, Field, SecretStr


class AuthSettings(BaseModel):
    # Signs the tokens. Whoever knows it can sign in as anyone, so there is no default value.
    jwt_secret: SecretStr | None = Field(None, min_length=32)
    # How long a sign-in lasts. The default is one work shift.
    token_minutes: int = Field(480, ge=5, le=1440)
