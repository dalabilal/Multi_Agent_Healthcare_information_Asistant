"""General medical Q&A with documented sources, and the LLM-validation guards."""
import httpx
import pytest

from app.config import settings
from app.services import medical_knowledge as mk
from app.services import smart_chat
from tests.conftest import make_pdf


def mkpatient(api, name="Lina Haddad"):
    return api.post("/patients", json={"full_name": name, "age": 54, "sex": "Female"}).json()["patient_id"]


class FakeLLM:
    def __init__(self, knowledge=None, compose=None, translate=None, medical=True):
        self._k, self._c, self._t, self._m = knowledge, compose, translate, medical
        self.calls = []
        self.styles = []
        self.standalone = None

    def scope(self, q):
        self.calls.append("scope")
        return self._m

    def contextualize(self, q, history):
        self.calls.append("contextualize")
        return self.standalone or q

    def translate(self, q):
        self.calls.append("translate")
        return self._t or []

    def knowledge(self, q, sources, style=None):
        self.calls.append("knowledge")
        self.styles.append(style)
        return self._k(sources) if callable(self._k) else self._k

    def compose(self, q, facts, style=None):
        self.calls.append("compose")
        self.styles.append(style)
        return self._c(facts) if callable(self._c) else self._c


def cites_first(sources):
    return {"answer": f"**{sources[0]['title']}** — here is the short version [1].", "cited_ids": [1]}


@pytest.fixture()
def llm_on(monkeypatch):
    fake = FakeLLM(knowledge=cites_first, compose=lambda facts: facts)
    monkeypatch.setattr(mk, "default_llm", lambda: fake)
    return fake


def test_general_question_answered_from_local_sources_with_links(api, llm_on):
    pid = mkpatient(api)
    r = api.post(f"/patients/{pid}/chat", json={"question": "What are the symptoms of pneumonia?"}).json()
    assert r["intent"] == "medical_knowledge" and r["status"] == "answered"
    assert r["generated_by"] == "llm"
    src = r["citations"][0]
    assert src["type"] == "medical_source" and src["url"].startswith("https://medlineplus.gov/")
    assert "[1]" in r["answer"] and "pneumonia" in r["answer"].lower()


def test_non_medical_question_is_politely_out_of_scope(api, llm_on):
    llm_on._m = False
    pid = mkpatient(api)
    r = api.post(f"/patients/{pid}/chat", json={"question": "What is the capital of France?"}).json()
    assert r["status"] == "out_of_scope" and r["citations"] == [] and "medical" in r["answer"].lower()
    ar = api.post(f"/patients/{pid}/chat", json={"question": "شو عاصمة فرنسا؟"}).json()
    assert ar["status"] == "out_of_scope" and "طبي" in ar["answer"]


def test_medical_question_without_any_source_does_not_guess(api, llm_on):
    pid = mkpatient(api)
    r = api.post(f"/patients/{pid}/chat", json={"question": "What is the treatment of zyxomaniasis syndrome?"}).json()
    assert r["status"] == "insufficient_evidence" and r["citations"] == []


def test_greeting_gets_friendly_reply(api, llm_on):
    pid = mkpatient(api)
    r = api.post(f"/patients/{pid}/chat", json={"question": "Hi"}).json()
    assert r["status"] == "answered" and r["intent"] == "smalltalk" and "Lina" in r["answer"]


def test_medical_question_with_llm_down_returns_clear_error(api):
    pid = mkpatient(api)  # no LLM configured in tests
    r = api.post(f"/patients/{pid}/chat", json={"question": "What are the symptoms of pneumonia?"}).json()
    assert r["status"] == "llm_unavailable" and "not connected" in r["answer"] and r["citations"] == []
    # records questions keep working without the LLM
    ok = api.post(f"/patients/{pid}/chat", json={"question": "What allergies does the patient have?"}).json()
    assert ok["status"] in ("answered", "insufficient_evidence")


def test_llm_that_raises_mid_request_is_reported_as_error(api):
    class Boom(FakeLLM):
        def knowledge(self, q, s, style=None):
            raise RuntimeError("down")
    r = smart_chat.ask(mkpatient(api), "What is pneumonia?", llm=Boom())
    assert r["status"] == "llm_unavailable"


def test_status_endpoint_reports_configuration(api, monkeypatch):
    off = api.get("/chat/status").json()
    assert off["llm_configured"] is False and off["llm_connected"] is False and off["message"]
    monkeypatch.setattr(settings, "use_llm_medical_qa", True)
    monkeypatch.setattr(settings, "openrouter_api_key", "sk-test")
    monkeypatch.setattr(mk, "_PROBE_CACHE", {"at": 0.0, "value": None})
    monkeypatch.setattr(mk, "_probe", lambda: None)
    assert api.get("/chat/status").json()["llm_connected"] is True
    monkeypatch.setattr(mk, "_PROBE_CACHE", {"at": 0.0, "value": None})
    def fail():
        raise ConnectionError("no route")
    monkeypatch.setattr(mk, "_probe", fail)
    down = api.get("/chat/status").json()
    assert down["llm_configured"] is True and down["llm_connected"] is False and "ConnectionError" in down["message"]


def test_asking_again_changes_the_wording(api, llm_on):
    pid = mkpatient(api)
    first = api.post(f"/patients/{pid}/chat", json={"question": "What is pneumonia?"}).json()
    history = [{"role": "user", "content": "What is pneumonia?"}, {"role": "assistant", "content": first["answer"]}]
    again = api.post(f"/patients/{pid}/chat", json={"question": "What is pneumonia?", "history": history}).json()
    assert again["rephrased"] is True and first["rephrased"] is False
    assert llm_on.styles[-1] and "differently" in llm_on.styles[-1] and first["answer"][:40] in llm_on.styles[-1]
    cue = api.post(f"/patients/{pid}/chat", json={"question": "explain again please", "history": history}).json()
    assert cue["rephrased"] is True and cue["intent"] == "medical_knowledge"  # re-asks the previous question
    third = history + [{"role": "user", "content": "What is pneumonia?"}, {"role": "assistant", "content": "x"}]
    api.post(f"/patients/{pid}/chat", json={"question": "What is pneumonia?", "history": third})
    assert "3 short bullet" in llm_on.styles[-1]


def test_asking_again_about_patient_data_gives_short_version(api, drug_db):
    pid = mkpatient(api)
    api.post(f"/patients/{pid}/files", files={"file": ("r.pdf", make_pdf(
        ["Medical Report\nCurrent medications:\n- Losartan 50 mg once daily\n- Metformin 500 mg twice daily"]), "application/pdf")})
    q = "What medications is the patient taking?"
    a1 = api.post(f"/patients/{pid}/chat", json={"question": q}).json()
    a2 = api.post(f"/patients/{pid}/chat", json={"question": q, "history": [
        {"role": "user", "content": q}, {"role": "assistant", "content": a1["answer"]}]}).json()
    assert a1["answer"].startswith("Sure!") and a2["rephrased"] and a2["answer"] != a1["answer"]
    assert "in short" in a2["answer"].lower() and "Losartan" in a2["answer"]


def test_patient_questions_do_not_become_general_answers(api, llm_on):
    pid = mkpatient(api)
    r = api.post(f"/patients/{pid}/chat", json={"question": "What is the patient's hypertension history?"}).json()
    assert r["intent"] != "medical_knowledge"


def test_drug_pair_question_uses_interaction_dataset(api, drug_db, llm_on):
    pid = mkpatient(api)
    r = api.post(f"/patients/{pid}/chat",
                 json={"question": "Is there an interaction between apixaban and bivalirudin?"}).json()
    # asked as a general question (no patient cue) -> documented dataset source
    kinds = {c.get("kind") for c in r["citations"]}
    assert "interaction_dataset" in kinds


def test_llm_answer_with_valid_citations_is_used(api):
    pid = mkpatient(api)
    llm = FakeLLM(knowledge={"answer": "**Pneumonia** is a lung infection [1].", "cited_ids": [1]})
    r = smart_chat.ask(pid, "What is pneumonia?", llm=llm)
    assert r["generated_by"] == "llm" and r["answer"].startswith("**Pneumonia**")


@pytest.mark.parametrize("bad", [
    {"answer": "Pneumonia is a lung infection.", "cited_ids": []},                 # no citation
    {"answer": "Lung infection [9].", "cited_ids": [9]},                           # unknown source id
    {"answer": "It resolves in 17 days [1].", "cited_ids": [1]},                   # invented number
])
def test_unsupported_llm_answers_fall_back_to_sources(api, bad):
    pid = mkpatient(api)
    r = smart_chat.ask(pid, "What is pneumonia?", llm=FakeLLM(knowledge=bad))
    assert r["generated_by"] == "sources" and "17 days" not in r["answer"]  # unsupported text is never shown


def test_patient_answer_is_rewritten_by_llm_only_if_supported(api, drug_db):
    pid = mkpatient(api)
    api.post(f"/patients/{pid}/files", files={"file": ("r.pdf", make_pdf(
        ["Medical Report\nCurrent medications:\n- Losartan 50 mg once daily"]), "application/pdf")})
    good = FakeLLM(compose="Your patient takes **Losartan 50 mg** once daily [1].")
    first = smart_chat.ask(pid, "What medications is the patient taking?", llm=good)
    assert first["generated_by"] == "llm"
    refs = {c["id"] for c in first["citations"]}
    assert 1 in refs
    for bad in ("Takes Losartan 500 mg [1].", "Takes Losartan 50 mg [7]."):
        r = smart_chat.ask(pid, "What medications is the patient taking?", llm=FakeLLM(compose=bad))
        assert r["generated_by"] == "deterministic" and "Losartan 50 mg" in r["answer"] or "Losartan" in r["answer"]
        assert "500" not in r["answer"]


def test_arabic_patient_question_routes_to_records(api, drug_db):
    pid = mkpatient(api)
    api.post(f"/patients/{pid}/files", files={"file": ("r.pdf", make_pdf(
        ["Medical Report\nCurrent medications:\n- Losartan 50 mg once daily"]), "application/pdf")})
    r = api.post(f"/patients/{pid}/chat", json={"question": "شو الأدوية الي بياخدها المريض؟"}).json()
    assert r["intent"] == "medications" and "Losartan" in r["answer"]
    adv = api.post(f"/patients/{pid}/chat", json={"question": "هل أوقف الدواء؟"}).json()
    assert adv["status"] == "declined"


def test_arabic_general_question_is_translated_then_answered(api):
    pid = mkpatient(api)
    llm = FakeLLM(translate=["pneumonia", "symptoms"],
                  knowledge={"answer": "الالتهاب الرئوي عدوى في الرئة [1].", "cited_ids": [1]})
    r = smart_chat.ask(pid, "شو أعراض الالتهاب الرئوي؟", llm=llm)
    assert "translate" in llm.calls and r["generated_by"] == "llm" and r["citations"]


# ------------------------------------------------------------- online sources (mocked HTTP)
MEDLINE_XML = """<nlmSearchResult><list>
<document url="https://medlineplus.gov/highbloodpressure.html" rank="0">
<content name="title">&lt;span class="qt0"&gt;High&lt;/span&gt; Blood Pressure</content>
<content name="FullSummary">&lt;p&gt;High blood pressure is when the force of blood is too high.&lt;/p&gt;</content>
</document></list></nlmSearchResult>"""
FDA_JSON = {"results": [{"warnings": ["Bleeding risk. Monitor INR."], "openfda": {"spl_set_id": ["abc-123"]}}]}


def test_online_sources_parse_and_degrade(monkeypatch):
    def fake_get(url, params=None, timeout=None):
        if "nlm.nih.gov" in url:
            return httpx.Response(200, text=MEDLINE_XML, request=httpx.Request("GET", url))
        return httpx.Response(200, json=FDA_JSON, request=httpx.Request("GET", url))
    monkeypatch.setattr(mk.httpx, "get", fake_get)
    med = mk.medlineplus_sources(["blood", "pressure"])
    assert med[0]["title"] == "High Blood Pressure" and "<" not in med[0]["text"]
    fda = mk.openfda_sources("warfarin", "What are the warnings of warfarin?")
    assert fda[0]["url"].endswith("setid=abc-123") and "Bleeding risk" in fda[0]["text"]

    def boom(*a, **k):
        raise httpx.ConnectError("offline")
    monkeypatch.setattr(mk.httpx, "get", boom)
    assert mk.medlineplus_sources(["x"]) == [] and mk.openfda_sources("warfarin", "q") == []


def test_collect_sources_uses_online_when_enabled(monkeypatch):
    monkeypatch.setattr(settings, "medical_sources_online", True)
    monkeypatch.setattr(mk, "medlineplus_sources",
                        lambda terms, limit=2: [{"kind": "medlineplus", "title": "Gout", "source_name": "MedlinePlus (NIH)",
                                                 "url": "https://medlineplus.gov/gout.html", "text": "Gout is arthritis."}])
    out = mk.collect_sources("What is gout?")
    assert out and out[0]["kind"] == "medlineplus" and out[0]["id"] == 1


# ---------------------------------------------------- questions about the patient (by name etc.)
def sara(api):
    return api.post("/patients", json={"full_name": "Sara Nasser", "age": 61, "sex": "Female",
                                       "medical_conditions": ["Hypertension"]}).json()["patient_id"]


@pytest.mark.parametrize("question,expect", [
    ("Tell me about Sara's records.", "Sara Nasser"),
    ("What is Sara's age?", "61"),
    ("How old is she?", "61"),
    ("What's the patient's name?", "Sara Nasser"),
    ("What is her condition?", "Hypertension"),
    ("شو عمر المريض؟", "61"),
    ("شو حالته؟", "Hypertension"),
])
def test_questions_about_the_patient_are_answered_from_the_record(api, llm_on, question, expect):
    pid = sara(api)
    r = api.post(f"/patients/{pid}/chat", json={"question": question}).json()
    assert r["status"] == "answered" and r["intent"] != "medical_knowledge", r
    assert expect in r["answer"]
    assert all(c["type"] != "medical_source" for c in r["citations"])


def test_patient_questions_work_even_when_ai_is_down(api):
    pid = sara(api)
    r = api.post(f"/patients/{pid}/chat", json={"question": "Tell me about Sara's records."}).json()
    assert r["status"] == "answered" and "Sara Nasser" in r["answer"]


# ------------------------------------------------------------------ conversation memory
def test_follow_up_is_resolved_with_the_llm(api, llm_on):
    pid = sara(api)
    llm_on.standalone = "What are the side effects of warfarin?"
    history = [{"role": "user", "content": "What is warfarin?"},
               {"role": "assistant", "content": "Warfarin is a blood thinner [1]."}]
    r = api.post(f"/patients/{pid}/chat", json={"question": "and what are its side effects?", "history": history}).json()
    assert "contextualize" in llm_on.calls
    assert r["intent"] == "medical_knowledge" and r["status"] == "answered"
    assert any("arfarin" in c["title"] for c in r["citations"])


def test_follow_up_without_llm_still_uses_the_earlier_question_for_patient_topics(api):
    pid = sara(api)
    history = [{"role": "user", "content": "What is the patient's name?"},
               {"role": "assistant", "content": "Sara Nasser"}]
    r = api.post(f"/patients/{pid}/chat", json={"question": "and her age?", "history": history}).json()
    assert r["intent"] == "demographics" and "61" in r["answer"]


def test_follow_up_retrieval_uses_previous_subject_without_llm(monkeypatch):
    seen = {}
    monkeypatch.setattr(mk, "collect_sources", lambda q, terms=None: seen.setdefault("q", q) and [])
    ctx_q, retrieval = smart_chat._resolve_context(
        "what are its side effects?", [{"role": "user", "content": "What is warfarin?"}], None)
    assert "warfarin" in retrieval.lower() and ctx_q == "what are its side effects?"


def test_standalone_questions_are_not_rewritten(api, llm_on):
    pid = sara(api)
    history = [{"role": "user", "content": "What is warfarin?"}, {"role": "assistant", "content": "x"}]
    api.post(f"/patients/{pid}/chat", json={"question": "What are the symptoms of pneumonia in adults?", "history": history})
    assert "contextualize" not in llm_on.calls
