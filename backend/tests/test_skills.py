"""Skills per role: a list per role, shown in the catalogue, mandatory in a request (US-06)."""
import pytest

from tests.conftest import HIRING_MANAGER, SOURCING_MANAGER
from tests.test_requests import body, create
from tests.test_versions import roles  # noqa: F401 (fixture)


def set_skills(client, role_id, skills, headers=SOURCING_MANAGER):
    return client.put(f"/api/roles/{role_id}/skills", json={"skills": skills}, headers=headers)


def test_new_role_has_no_skills_and_catalogue_shows_them(client, roles):
    assert client.get(f"/api/roles/{roles['Backend']}/skills").json() == []
    assert set_skills(client, roles["Backend"], ["Java", "Python"]).json() == ["Java", "Python"]
    cat = client.get("/api/catalogue").json()
    backend = next(r for c in cat["categories"] for r in c["roles"] if r["id"] == roles["Backend"])
    assert backend["skills"] == ["Java", "Python"]
    listed = next(r for r in client.get("/api/roles").json() if r["id"] == roles["Backend"])
    assert listed["skills"] == ["Java", "Python"]


def test_skill_list_is_replaced_trimmed_and_deduplicated(client, roles):
    set_skills(client, roles["Backend"], ["Java", "Python"])
    r = set_skills(client, roles["Backend"], ["  SQL ", "sql", "Docker"])
    assert r.json() == ["Docker", "SQL"]


@pytest.mark.parametrize("skills", [[], [" "], ["x" * 51], ["a"] * 0 + [str(i) for i in range(31)]])
def test_bad_skill_lists_are_refused(client, roles, skills):
    assert set_skills(client, roles["Backend"], skills).status_code == 422


def test_only_sourcing_manager_changes_skills_and_role_must_exist(client, roles):
    assert set_skills(client, roles["Backend"], ["Java"], HIRING_MANAGER).status_code == 403
    assert set_skills(client, "nope", ["Java"]).status_code == 404
    assert client.get("/api/roles/nope/skills").status_code == 404


def test_skill_change_is_in_the_audit_trail(client, roles):
    set_skills(client, roles["Backend"], ["Java"])
    entry = client.get("/api/audit-log", headers=SOURCING_MANAGER).json()[0]
    assert entry["action"] == "UPDATE_SKILLS" and "Java" in entry["detail"]


def test_request_needs_at_least_one_skill_when_the_role_has_a_list(client, roles):
    set_skills(client, roles["Backend"], ["Java", "Python"])
    r = create(client, body(roles))
    assert r.status_code == 422 and "at least one skill" in r.json()["detail"]
    r = create(client, body(roles, requiredSkills=[]))
    assert r.status_code == 422


def test_request_accepts_only_skills_of_the_role_and_uses_catalogue_spelling(client, roles):
    set_skills(client, roles["Backend"], ["Java", "REST APIs"])
    bad = create(client, body(roles, requiredSkills=["Java", "Cobol"]))
    assert bad.status_code == 422 and "Cobol" in bad.json()["detail"] and "Allowed: Java, REST APIs" in bad.json()["detail"]
    ok = create(client, body(roles, requiredSkills=["java", "rest apis"]))
    assert ok.status_code == 201 and ok.json()["requiredSkills"] == ["Java", "REST APIs"]


def test_role_without_skill_list_keeps_free_text(client, roles):
    assert create(client, body(roles)).status_code == 201
    assert create(client, body(roles, source="GROUP1_VACANCY", sourceReference="v1", requiredSkills=["Anything"])).json()["requiredSkills"] == ["Anything"]


def test_repeated_intake_returns_existing_request_even_if_skills_changed_since(client, roles):
    first = create(client, body(roles, source="GROUP1_VACANCY", sourceReference="v9", requiredSkills=["Java"]))
    assert first.status_code == 201
    set_skills(client, roles["Backend"], ["Python"])
    again = create(client, body(roles, source="GROUP1_VACANCY", sourceReference="v9", requiredSkills=["Java"]))
    assert again.status_code == 200 and again.json()["requestId"] == first.json()["requestId"]


def test_start_catalogue_has_five_skills_for_every_role(client):
    from app.seed_catalogue import CATALOGUE, seed_catalogue

    assert seed_catalogue() is True
    assert seed_catalogue() is False  # second call changes nothing
    cat = client.get("/api/catalogue").json()
    roles_in_catalogue = {r["name"]: r["skills"] for c in cat["categories"] for r in c["roles"]}
    assert len(roles_in_catalogue) == 22
    assert {c["name"] for c in cat["categories"]} == set(CATALOGUE)
    assert all(len(skills) == 5 for skills in roles_in_catalogue.values())


def test_start_catalogue_merges_into_existing_data_without_changing_it(client):
    from app.seed_catalogue import seed_catalogue

    cat = client.post("/api/role-categories", json={"name": "development"}, headers=SOURCING_MANAGER).json()
    mine = client.post("/api/roles", json={"category_id": cat["id"], "name": "backend developer"}, headers=SOURCING_MANAGER).json()
    set_skills(client, mine["id"], ["Own skill"])
    assert seed_catalogue() is True
    all_roles = client.get("/api/roles").json()
    assert len(all_roles) == 22  # the existing role was reused, not duplicated
    assert next(r for r in all_roles if r["id"] == mine["id"])["skills"] == ["Own skill"]
    assert len(client.get("/api/role-categories").json()) == 5
