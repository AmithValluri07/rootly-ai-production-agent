from dotenv import load_dotenv

load_dotenv()
from fastapi import FastAPI, HTTPException

from app.api.schemas import IncidentCreate
from app.agent.orchestrator import investigate_incident
from app.agent.state_machine import get_incident, list_incidents


app = FastAPI(
    title="Rootly AI Production Agent",
    description="AI-powered production incident investigation and debugging platform",
    version="1.0.0",
)


@app.get("/")
def home():
    return {
        "application": "Rootly AI Production Agent",
        "status": "online",
        "message": "Detect. Investigate. Resolve. Verify.",
    }


@app.post("/incidents")
def create_new_incident(incident: IncidentCreate):
    return investigate_incident(incident)


@app.get("/incidents")
def get_all_incidents():
    return {
        "total": len(list_incidents()),
        "incidents": list_incidents(),
    }


@app.get("/incidents/{incident_id}")
def get_incident_details(incident_id: str):
    incident = get_incident(incident_id)

    if incident is None:
        raise HTTPException(
            status_code=404,
            detail="Incident not found",
        )

    return incident
