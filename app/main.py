from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.routers import applications, consultation, contact, hr_auth, jobs


app = FastAPI(
    title="KoForge API",
    version="1.1.0",
)

cors_origins = [
    origin.strip()
    for origin in settings.CORS_ORIGINS.split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)

app.include_router(contact.router)
app.include_router(consultation.router)
app.include_router(hr_auth.router)
app.include_router(jobs.router)
app.include_router(applications.router)


@app.get("/")
def root():
    return {"message": "KoForge Backend is running"}


@app.get("/api/health")
def health_check():
    return {"status": "healthy"}
