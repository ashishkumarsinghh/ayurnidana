"""HTTP boundary: validation, session authorization, and application services."""
from functools import lru_cache
import os
from typing import Annotated, Literal
from fastapi import Cookie, Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator
from ayurnidana.core.models import Gender
from ayurnidana.core.consultation import evaluate_consultation
from ayurnidana.core.layman_mapper import SYMPTOM_DEFINITIONS, extract_symptoms_with_ai
from ayurnidana.knowledge.ai_consultant import AIConsultant
from ayurnidana.api import database as db

app = FastAPI(title="AyurNidana API")
app.add_middleware(CORSMiddleware,
    allow_origins=[o.strip() for o in os.getenv("ALLOWED_ORIGINS", "http://localhost:3000").split(",") if o.strip() and o.strip() != "*"],
    allow_credentials=True, allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "X-Requested-With"])

@app.middleware("http")
async def protect_requests(request: Request, call_next):
    # Custom headers cannot be submitted by cross-site HTML forms.
    if request.method == "POST" and request.headers.get("x-requested-with") != "AyurNidana":
        return JSONResponse(status_code=403, content={"detail": "Missing request protection header."})
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response

@lru_cache
def get_ai():
    return AIConsultant()

def current_user(ayurnidana_session: Annotated[str | None, Cookie()] = None):
    user = db.get_session_user(ayurnidana_session)
    if not user:
        raise HTTPException(401, "Please sign in to access your history.")
    return user

class RequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

class AuthRequest(RequestModel):
    identity: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=256)

class RegisterRequest(RequestModel):
    username: str = Field(min_length=3, max_length=100)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=256)
    full_name: str = Field(max_length=200)
    age: int = Field(ge=1, le=120)
    gender: Gender

class ExtractRequest(RequestModel):
    story: str = Field(min_length=1, max_length=10000)

class ConsultRequest(RequestModel):
    patient_name: str = Field(min_length=1, max_length=200)
    age: int = Field(ge=1, le=120)
    gender: Gender
    symptoms: dict[str, Literal["sometimes", "constant"]] = Field(max_length=150)
    tongue: Literal["clean", "white", "red", "dry"]
    stool: Literal["normal", "hard", "loose", "sticky"]
    hunger: Literal["normal", "intense", "irregular", "weak"]
    comorbidities: str = Field(default="", max_length=5000)

    @field_validator("symptoms")
    @classmethod
    def known_symptoms(cls, value):
        if set(value) - SYMPTOM_DEFINITIONS.keys():
            raise ValueError("Unrecognized symptom identifiers")
        return value

class ChatRequest(RequestModel):
    patient_summary: str = Field(max_length=10000)
    diagnosis_summary: str = Field(max_length=15000)
    treatment_summary: str = Field(max_length=30000)
    user_question: str = Field(min_length=1, max_length=5000)

class SaveHistoryRequest(RequestModel):
    user_id: int | None = None  # Older clients: checked, never trusted as authority.
    story: str = Field(max_length=10000)
    symptoms: dict = Field(max_length=150)
    primary_condition: str = Field(max_length=500)
    sanskrit_name: str = Field(max_length=500)
    dosha_scores: dict[str, float]
    treatment_summary: str = Field(max_length=30000)
    case_sheet_md: str = Field(default="", max_length=100000)

def set_session(response, user, request):
    old = request.cookies.get("ayurnidana_session")
    if old:
        db.delete_session(old)
    response.set_cookie("ayurnidana_session", db.create_session(user["id"]),
        httponly=True, secure=os.getenv("COOKIE_SECURE", "false").lower() == "true",
        samesite="lax", max_age=db.SESSION_SECONDS, path="/")

@app.get("/api/health")
def health():
    return {"status": "ok"}

@app.post("/api/auth/login")
def login(req: AuthRequest, response: Response, request: Request):
    ok, msg, user = db.authenticate_user(req.identity, req.password)
    if not ok:
        raise HTTPException(401, msg)
    set_session(response, user, request)
    return {"user": user, "message": msg}

@app.post("/api/auth/register", status_code=201)
def register(req: RegisterRequest, response: Response, request: Request):
    ok, msg, user = db.register_user(**req.model_dump())
    if not ok:
        raise HTTPException(400, msg)
    set_session(response, user, request)
    return {"user": user, "message": msg}

@app.get("/api/auth/me")
def me(user=Depends(current_user)):
    return {"user": user}

@app.post("/api/auth/logout")
def logout(request: Request, response: Response):
    token = request.cookies.get("ayurnidana_session")
    if token:
        db.delete_session(token)
    response.delete_cookie("ayurnidana_session", path="/")
    return {"message": "Signed out."}

@app.get("/api/symptoms")
def get_symptoms():
    return SYMPTOM_DEFINITIONS

@app.post("/api/symptoms/extract")
def extract_symptoms(req: ExtractRequest, ai=Depends(get_ai)):
    return {"extracted": extract_symptoms_with_ai(req.story, ai)}

@app.post("/api/consult")
def run_consultation(req: ConsultRequest):
    try:
        return evaluate_consultation(req)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

@app.post("/api/chat")
def ask_vaidya(req: ChatRequest, ai=Depends(get_ai)):
    if not ai.is_configured():
        raise HTTPException(503, "The AI assistant is currently unavailable.")
    return {"reply": ai.synthesize_consultation(**req.model_dump(), mode="layman")}

@app.get("/api/history")
def history(user=Depends(current_user)):
    return db.get_user_consultations(user["id"])

@app.get("/api/history/{user_id}")
def legacy_history(user_id: int, user=Depends(current_user)):
    if user_id != user["id"]:
        raise HTTPException(403, "You can only access your own history.")
    return db.get_user_consultations(user["id"])

@app.post("/api/history", status_code=201)
def save_hist(req: SaveHistoryRequest, user=Depends(current_user)):
    if req.user_id is not None and req.user_id != user["id"]:
        raise HTTPException(403, "You can only save your own history.")
    cid = db.save_consultation(user["id"], req.story, req.symptoms, req.primary_condition,
        req.sanskrit_name, req.dosha_scores, req.treatment_summary, req.case_sheet_md)
    return {"id": cid}
