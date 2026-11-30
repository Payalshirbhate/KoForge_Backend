import httpx
from fastapi import HTTPException
from app.config import settings


RECAPTCHA_VERIFY_URL = (
    "https://www.google.com/recaptcha/api/siteverify"
)


async def verify_recaptcha(token: str) -> bool:

    if not token or not token.strip():
        raise HTTPException(
            status_code=400,
            detail="Please complete reCAPTCHA verification."
        )

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:

            response = await client.post(
                RECAPTCHA_VERIFY_URL,
                data={
                    "secret": settings.RECAPTCHA_SECRET_KEY.get_secret_value(),
                    "response": token
                }
            )

            response.raise_for_status()
            result = response.json()

    except (httpx.HTTPError, ValueError):
        raise HTTPException(
            status_code=503,
            detail="Verification service unavailable. Please try again."
        )

    if not result.get("success"):
        raise HTTPException(
            status_code=400,
            detail="reCAPTCHA verification failed. Please try again."
        )

    return True