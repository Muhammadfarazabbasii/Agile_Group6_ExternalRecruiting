"""Start catalogue of Group 6: categories, roles and 5 skills per role (US-01 and US-06).

Added at every start when the environment variable SEED_CATALOGUE=true (see main.py), or by hand:
    python -m app.seed_catalogue
Later changes are made in the app (roles) or with PUT /api/roles/{id}/skills (skills). The skill lists are a first
proposal of the AI assistant and have to be checked by the team.
"""
import os

from sqlalchemy import select

from .audit import log
from .auth import User
from .database import Base, SessionLocal, engine
from .models import AuditLog, Role, RoleCategory, RoleSkill
from .seed import seed

SEED_ACTOR = "abbasi"  # entries of the start catalogue are written in the audit trail under this name (env SEED_ACTOR changes it)

CATALOGUE: dict[str, dict[str, list[str]]] = {
    "Development": {
        "Frontend Developer": ["React", "TypeScript", "HTML and CSS", "Accessibility", "Frontend testing"],
        "Mobile Developer": ["Android (Kotlin)", "iOS (Swift)", "Flutter", "Mobile UI design", "App store release"],
        "Backend Developer": ["Java", "Python", "REST APIs", "SQL databases", "Microservices"],
        "Software Architect": ["Software architecture", "Domain-driven design", "Cloud architecture", "API design", "Technical leadership"],
    },
    "Consulting": {
        "Business Analyst": ["Requirements analysis", "Process modelling (BPMN)", "Stakeholder management", "SQL basics", "User acceptance testing"],
        "Requirements Engineer": ["Requirements elicitation", "User stories", "Use case modelling", "Traceability", "Specification writing"],
        "Scrum Master": ["Scrum", "Facilitation", "Impediment removal", "Agile metrics", "Team coaching"],
        "Product Owner": ["Product backlog", "Roadmapping", "Prioritisation", "Stakeholder communication", "Release planning"],
        "Agile Coach": ["Agile transformation", "Scaled agile (SAFe)", "Kanban", "Workshop facilitation", "Change management"],
        "Project Manager": ["Project planning", "Budget control", "Risk management", "Stakeholder reporting", "PMP or PRINCE2"],
    },
    "Operations": {
        "DevOps Engineer": ["CI/CD pipelines", "Docker", "Kubernetes", "Infrastructure as code", "Monitoring"],
        "Cloud Engineer": ["Azure", "AWS", "Cloud networking", "Cost optimisation", "Terraform"],
        "Site Reliability Engineer": ["Incident management", "Observability", "SLO and SLI", "Automation scripting", "Capacity planning"],
        "System Administrator": ["Linux administration", "Windows Server", "Backup and recovery", "Network basics", "Patch management"],
    },
    "Data": {
        "Data Engineer": ["SQL", "Python", "ETL and ELT pipelines", "Apache Spark", "Data warehousing"],
        "Data Scientist": ["Machine learning", "Python", "Statistics", "Data visualisation", "Model deployment"],
        "Data Architect": ["Data modelling", "Data governance", "Data lake design", "Master data management", "Cloud data platforms"],
        "BI Developer": ["Power BI", "SQL", "Dashboard design", "DAX", "Data modelling"],
    },
    "Security": {
        "Security Engineer": ["Application security", "Cloud security", "SIEM", "Vulnerability management", "Security automation"],
        "Penetration Tester": ["Web application testing", "Network penetration testing", "OWASP Top 10", "Reporting", "Red team basics"],
        "Security Architect": ["Zero trust", "Threat modelling", "ISO 27001", "Security architecture patterns", "Risk assessment"],
        "IAM Specialist": ["Identity governance", "Single sign-on", "Multi-factor authentication", "Azure AD / Entra ID", "Privileged access management"],
    },
}


def _has_entry(db, entity: str, entity_id: str, action: str) -> bool:
    return db.scalar(select(AuditLog.id).where(AuditLog.entity == entity, AuditLog.entity_id == entity_id, AuditLog.action == action)) is not None


def seed_catalogue() -> bool:
    """Adds what is missing, never deletes or changes anything that exists (safe to run at every start).
    Categories and roles are matched by name (upper/lower case does not matter). Skills are only written for a role
    that has none yet. Every category and role without a CREATE entry in the audit trail gets one (also those that were added
    before), written under the name abbasi, and a role with skills gets an UPDATE_SKILLS entry. Returns True if something was written."""
    changed = False
    actor = User(name=os.getenv("SEED_ACTOR", "").strip() or SEED_ACTOR, role="SOURCING_MANAGER")
    with SessionLocal() as db:
        for category_name, roles in CATALOGUE.items():
            category = next((c for c in db.scalars(select(RoleCategory)).all() if c.name.lower() == category_name.lower()), None)
            if category is None:
                category = RoleCategory(name=category_name)
                db.add(category)
                db.flush()
                changed = True
            for role_name, skills in roles.items():
                role = next((r for r in category.roles if r.name.lower() == role_name.lower()), None)
                if role is None:
                    role = Role(category_id=category.id, name=role_name)
                    db.add(role)
                    db.flush()
                    changed = True
                if not role.skills:
                    role.skills = [RoleSkill(name=name) for name in skills]
                    changed = True
                    log(db, actor, "role", role.id, "UPDATE_SKILLS", f"skills of '{role.name}': none -> {', '.join(skills)}")
                if not _has_entry(db, "role", role.id, "CREATE"):
                    log(db, actor, "role", role.id, "CREATE", f"name={role.name}, category={category.name}")
                    changed = True
            if not _has_entry(db, "role_category", category.id, "CREATE"):
                log(db, actor, "role_category", category.id, "CREATE", f"name={category.name}")
                changed = True
        db.commit()
    return changed


if __name__ == "__main__":
    Base.metadata.create_all(engine)
    seed()
    print("catalogue written" if seed_catalogue() else "catalogue complete, nothing changed")
