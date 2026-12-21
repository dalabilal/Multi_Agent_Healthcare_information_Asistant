import fs from "fs";
import path from "path";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "../App";
import { PID, baseRoutes, files, mockFetch, reply, report, runDetail, stage } from "../testUtils";

const open = async (tabName) => {
  render(<App />);
  userEvent.click(await screen.findByRole("button", { name: /Maria Santos/ }));
  userEvent.click(await screen.findByRole("tab", { name: tabName }));
};

describe("X-ray pipeline and Grad-CAM", () => {
  test("shows the six real stages with their recorded status", async () => {
    mockFetch(baseRoutes());
    await open("Chest X-ray");
    const list = await screen.findByRole("list", { name: "X-ray pipeline" });
    const items = within(list).getAllByRole("listitem");
    expect(items).toHaveLength(6);
    expect(items.map((i) => within(i).getByText(/^\d\. /).textContent)).toEqual([
      "1. Upload", "2. Validation", "3. Preprocessing", "4. Model inference", "5. Grad-CAM", "6. Final result",
    ]);
    expect(within(screen.getByTestId("stage-validation")).getByText("224x224 grayscale PNG")).toBeInTheDocument();
    expect(within(screen.getByTestId("stage-inference")).getByText("completed")).toBeInTheDocument();
  });

  test("a failed stage is displayed as failed, not as completed", async () => {
    const pipeline = [stage("upload", "Upload"), stage("validation", "Validation"),
      stage("preprocessing", "Preprocessing", "failed", "Could not decode image"),
      stage("inference", "Model inference", "skipped", "Skipped after failure")];
    const detail = { ...runDetail, report: { ...report, xray_results: [{ ...report.xray_results[0], status: "failed", pipeline, explainability: null }] } };
    mockFetch(baseRoutes([["GET", `/patients/${PID}/analyses/run_1`, detail]]));
    await open("Chest X-ray");
    const failed = await screen.findByTestId("stage-preprocessing");
    expect(within(failed).getByText("failed")).toBeInTheDocument();
    expect(within(failed).getByText("Could not decode image")).toBeInTheDocument();
    expect(within(screen.getByTestId("stage-inference")).getByText("skipped")).toBeInTheDocument();
    expect(screen.getByText(/No Grad-CAM images were produced/)).toBeInTheDocument();
  });

  test("scores are bars with the not-a-diagnosis note", async () => {
    mockFetch(baseRoutes());
    await open("Chest X-ray");
    const scores = await screen.findByLabelText("Model scores");
    expect(within(scores).getByText("61.0%")).toBeInTheDocument();
    expect(screen.getByText(/Model scores are not diagnoses/)).toBeInTheDocument();
  });

  test("original, heatmap and overlay come from the run's artifacts and can be compared", async () => {
    mockFetch(baseRoutes());
    await open("Chest X-ray");
    const original = await screen.findByAltText("Original (Cardiomegaly)");
    expect(original.getAttribute("src")).toMatch(/\/analysis\/run_1\/artifacts\/x1_original\.png$/);
    expect(screen.getByAltText("Heatmap (Cardiomegaly)").getAttribute("src")).toMatch(/x1_heatmap\.png$/);
    expect(screen.getByAltText("Overlay (Cardiomegaly)").getAttribute("src")).toMatch(/x1_overlay\.png$/);

    const overlay = screen.getByAltText("Compare: overlay");
    const slider = screen.getByRole("slider", { name: /compare original and overlay/i });
    expect(slider).toHaveValue("50");
    fireEvent.change(slider, { target: { value: "80" } });
    expect(screen.getByText(/Overlay 80% · Original 20%/)).toBeInTheDocument();
    expect(overlay.style.clipPath).toBe("inset(0 20% 0 0)");
  });

  test("no completed analysis shows an empty state", async () => {
    mockFetch(baseRoutes([["GET", `/patients/${PID}/analyses`, []]]));
    await open("Chest X-ray");
    expect(await screen.findByText("No completed analysis yet")).toBeInTheDocument();
  });
});

describe("drug interactions", () => {
  test("groups results by evaluation status and only shows severity when the dataset has it", async () => {
    mockFetch(baseRoutes());
    await open("Medicine safety");
    const found = await screen.findByRole("region", { name: "Possible interactions" });
    expect(within(found).getByText(/A possible interaction was found between Apixaban and Bivalirudin/)).toBeInTheDocument();
    expect(within(found).getByText(/Please review it with your doctor or pharmacist — the doctor’s assessment decides what to do/)).toBeInTheDocument();
    expect(within(found).getByText("Severity: Major")).toBeInTheDocument();
    expect(within(found).getByText("Increased bleeding risk.")).toBeInTheDocument();

    const none = screen.getByRole("region", { name: "No interaction recorded" });
    expect(within(none).getByText(/Losartan \+ Metformin/)).toBeInTheDocument();
    expect(within(none).getByText(/this does not guarantee safety/)).toBeInTheDocument();
    expect(within(none).queryByText(/doctor’s assessment/)).not.toBeInTheDocument();
    expect(within(none).queryByText(/Severity/)).not.toBeInTheDocument();

    const notEval = screen.getByRole("region", { name: "Could not be checked" });
    expect(within(notEval).getByText("xyzcillin is not in the dataset.")).toBeInTheDocument();
    expect(screen.getAllByText(/does not mean the combination is safe/)[0]).toBeInTheDocument();
  });

  test("each group is its own scroll container", async () => {
    const many = Array.from({ length: 40 }, (_, i) => ({
      drug_a: `drug${i}`, drug_b: `other${i}`, evaluation_status: "no_interaction_found", interaction_found: null,
    }));
    const detail = { ...runDetail, report: { ...report, drug_interactions: [...report.drug_interactions, ...many] } };
    mockFetch(baseRoutes([["GET", `/patients/${PID}/analyses/run_1`, detail]]));
    await open("Medicine safety");
    const region = await screen.findByTestId("drug-scroll-no_interaction_found");
    expect(region).toHaveClass("scroll-region", "drug-scroll");
    expect(within(region).getAllByRole("listitem")).toHaveLength(41);
  });

  test("brand inputs are shown next to the normalized ingredient", async () => {
    const detail = { ...runDetail, report: { ...report, drug_interactions: [
      { drug_a: "metformin", drug_a_input: "Glucophage 500 mg", drug_b: "losartan", evaluation_status: "no_interaction_found" }] } };
    mockFetch(baseRoutes([["GET", `/patients/${PID}/analyses/run_1`, detail]]));
    await open("Medicine safety");
    expect(await screen.findByText(/Entered as: “Glucophage 500 mg”/)).toBeInTheDocument();
  });

  test("empty state when no pairs were evaluated", async () => {
    const detail = { ...runDetail, report: { ...report, drug_interactions: [] } };
    mockFetch(baseRoutes([["GET", `/patients/${PID}/analyses/run_1`, detail]]));
    await open("Medicine safety");
    expect(await screen.findByText("No medicine pairs were checked")).toBeInTheDocument();
  });
});

describe("scrolling is independent per section (CSS contract)", () => {
  const css = fs.readFileSync(path.join(__dirname, "../ui.css"), "utf8");
  const rule = (selector) => css.match(new RegExp(`${selector.replace(/[.]/g, "\\.")}\\s*\\{([^}]*)\\}`))?.[1] || "";

  test("scroll regions have a max height and overflow-y auto", () => {
    expect(rule(".scroll-region")).toMatch(/max-height:\s*420px/);
    expect(rule(".scroll-region")).toMatch(/overflow-y:\s*auto/);
    expect(rule(".drug-scroll")).toMatch(/max-height:\s*420px/);
    expect(rule(".chat-scroll")).toMatch(/overflow|max-height/);
  });

  test("long filenames wrap", () => {
    expect(rule(".wrap")).toMatch(/overflow-wrap:\s*anywhere/);
  });

  test("lists in the app use the scroll class", async () => {
    mockFetch(baseRoutes());
    await open("Files");
    expect(await screen.findByRole("list", { name: "Patient files" })).toHaveClass("scroll-region");
  });
});

describe("timeline", () => {
  const events = [
    { event_id: "e0", event_type: "patient_registered", event_date: "2025-01-10T08:00:00+00:00", date_source: "recorded", title: "Patient registered", description: null, source_name: null, file_id: null },
    { event_id: "e1", event_type: "lab_results", event_date: "2025-03-14T00:00:00+00:00", date_source: "document_exam_date", title: "Laboratory results (2 values)", description: "glucose, creatinine", source_name: "lab_report_march.pdf", file_id: "f1", source_id: "f1" },
    { event_id: "e2", event_type: "medication_change", event_date: "2025-09-02T00:00:00+00:00", date_source: "recorded", title: "Medication: dose change – losartan", description: "Losartan changed from 50 mg to 100 mg.", source_name: "lab_report_march.pdf", file_id: "f1", source_id: "c1", source_type: "change" },
    { event_id: "e3", event_type: "xray_analyzed", event_date: "2026-03-02T10:00:00+00:00", date_source: "recorded", title: "X-ray analysed", description: "chest.png", source_name: "chest.png", file_id: "f2", run_id: "run_1" },
  ];
  const evidenceItems = [
    { finding_id: "l1", category: "lab_result", label: "glucose", file_id: "f1", details: { value: "150", unit: "mg/dL", reference_range: "70-99", flag: "high" } },
    { finding_id: "l2", category: "lab_result", label: "creatinine", file_id: "f1", details: { value: "1.4", unit: "mg/dL", reference_range: null, flag: null } },
    { finding_id: "x1", category: "xray_prediction", label: "Cardiomegaly", file_id: "f2", run_id: "run_1", details: { score: 0.61 } },
  ];
  const changeItems = [
    { change_id: "c1", category: "medication", change_type: "dose_change", subject: "losartan", file_id: "f1", status: "pending", message: "x",
      previous: { original: "Losartan 50 mg once daily" }, current: { original: "Losartan 100 mg once daily" } },
    { change_id: "c2", category: "lab", change_type: "lab_value_changed", subject: "glucose", file_id: "f1", status: "informational", message: "x",
      previous: { value: "126" }, current: { value: "150", difference: 24 } },
  ];
  const routes = (extra = []) => baseRoutes([
    ["GET", /\/timeline/, events], ["GET", /\/evidence/, evidenceItems], ["GET", `/patients/${PID}/changes`, changeItems], ...extra,
  ]);
  const setWidth = (w) => { Object.defineProperty(window, "innerWidth", { value: w, configurable: true, writable: true }); };
  afterEach(() => setWidth(1024));

  test("draws coloured label pills for the real events and the enrolment date", async () => {
    mockFetch(routes());
    setWidth(1200);
    await open("Timeline");
    const track = await screen.findByTestId("horizontal-timeline");
    expect(within(track).getByRole("button", { name: /NEW LAB REPORT/ })).toBeInTheDocument();
    expect(within(track).getByRole("button", { name: /DOSE CHANGE/ })).toBeInTheDocument();
    expect(within(track).getByRole("button", { name: /X-RAY ANALYSED/ })).toBeInTheDocument();
    expect(within(track).getByText(/ENROLLED Jan 10, 2025/)).toBeInTheDocument();
    expect(within(track).getByText("2025")).toBeInTheDocument();
    expect(within(track).getByText("2026")).toBeInTheDocument();
    expect(track.querySelector(".htl-scroll")).toHaveClass("scroll-x");
    // every pill carries its group colour (regression: pills rendered transparent)
    expect(within(track).getByRole("button", { name: /NEW LAB REPORT/ }).closest(".htl-slot").style.getPropertyValue("--c")).toBe("#3aa99b");
    expect(within(track).getByRole("button", { name: /DOSE CHANGE/ }).closest(".htl-slot").style.getPropertyValue("--c")).toBe("#1f3d52");
  });

  test("the feed shows real tiles: lab values with the document's range and the previous value", async () => {
    mockFetch(routes());
    setWidth(1200);
    await open("Timeline");
    const card = await screen.findByTestId("tl-card-e1");
    expect(within(card).getByText("Laboratory results (2 values)")).toBeInTheDocument();
    expect(within(card).getByText("Glucose")).toBeInTheDocument();
    expect(within(card).getByText("126")).toBeInTheDocument(); // previous value
    expect(within(card).getByText("+24 vs before")).toBeInTheDocument();
    expect(within(card).getByText("high")).toBeInTheDocument();
    expect(within(card).getByText("range 70-99")).toBeInTheDocument();
    // creatinine has no range in the document -> no flag, no range
    const creat = within(card).getByText("Creatinine").closest("li");
    expect(within(creat).queryByText(/range/)).not.toBeInTheDocument();
    expect(within(creat).queryByText("high")).not.toBeInTheDocument();
    expect(within(screen.getByTestId("tl-card-e2")).getByText("Losartan 100 mg once daily")).toBeInTheDocument();
    expect(within(screen.getByTestId("tl-card-e3")).getByText("61.0%")).toBeInTheDocument();
    expect(within(card).getByText(/From lab_report_march.pdf/)).toBeInTheDocument();
    expect(screen.getByTestId("timeline-feed")).toHaveClass("scroll-region");
  });

  test("clicking a label highlights its card in the feed", async () => {
    mockFetch(routes());
    setWidth(1200);
    await open("Timeline");
    const track = await screen.findByTestId("horizontal-timeline");
    expect(screen.getByTestId("tl-card-e2")).not.toHaveClass("is-highlighted");
    userEvent.click(within(track).getByRole("button", { name: /DOSE CHANGE/ }));
    await waitFor(() => expect(screen.getByTestId("tl-card-e2")).toHaveClass("is-highlighted"));
    expect(screen.getByTestId("tl-card-e1")).not.toHaveClass("is-highlighted");
  });

  test("date range buttons and custom dates filter what is shown", async () => {
    mockFetch(routes());
    setWidth(1200);
    await open("Timeline");
    await screen.findByTestId("tl-card-e1");
    expect(screen.getByRole("button", { name: "All records" })).toHaveAttribute("aria-pressed", "true");
    userEvent.click(screen.getByRole("button", { name: "Last 30 days" })); // all sample events are older
    expect(await screen.findByText("No events in this date range")).toBeInTheDocument();
    userEvent.click(screen.getByRole("button", { name: "All records" }));
    await screen.findByTestId("tl-card-e1");
    fireEvent.change(screen.getByLabelText("From date"), { target: { value: "2025-06-01" } });
    fireEvent.change(screen.getByLabelText("To date"), { target: { value: "2025-12-31" } });
    expect(await screen.findByTestId("tl-card-e2")).toBeInTheDocument();
    expect(screen.queryByTestId("tl-card-e1")).not.toBeInTheDocument();
    expect(screen.queryByTestId("tl-card-e3")).not.toBeInTheDocument();
  });

  test("feed tabs narrow the list to one kind of event", async () => {
    mockFetch(routes());
    setWidth(1200);
    await open("Timeline");
    await screen.findByTestId("tl-card-e1");
    userEvent.click(screen.getByRole("tab", { name: "Lab results" }));
    expect(screen.getByTestId("tl-card-e1")).toBeInTheDocument();
    expect(screen.queryByTestId("tl-card-e2")).not.toBeInTheDocument();
    userEvent.click(screen.getByRole("tab", { name: "X-ray" }));
    expect(screen.getByTestId("tl-card-e3")).toBeInTheDocument();
    expect(screen.queryByTestId("tl-card-e1")).not.toBeInTheDocument();
    userEvent.click(screen.getByRole("tab", { name: "All activity" }));
    expect(screen.getByTestId("tl-card-e1")).toBeInTheDocument();
  });

  test("on a phone the timeline switches to the vertical layout", async () => {
    mockFetch(routes());
    setWidth(390);
    await open("Timeline");
    expect(await screen.findByTestId("vertical-timeline")).toBeInTheDocument();
    expect(screen.queryByTestId("horizontal-timeline")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /NEW LAB REPORT/ })).toBeInTheDocument();
  });

  test("empty state", async () => {
    mockFetch(baseRoutes([["GET", /\/timeline/, []]]));
    await open("Timeline");
    expect(await screen.findByText("Nothing on the timeline yet")).toBeInTheDocument();
  });
});

describe("evidence explorer", () => {
  test("shows verification status; model output has no document source", async () => {
    mockFetch(baseRoutes());
    await open("Evidence");
    const list = await screen.findByRole("list", { name: "Evidence items" });
    expect(within(list).getByText("Verified from source")).toBeInTheDocument();
    expect(within(list).getByText("Model prediction")).toBeInTheDocument();
    expect(within(list).getByText(/Document: lab_report_march.pdf · page 1/)).toBeInTheDocument();
    expect(within(list).getByText("Confidence 90%")).toBeInTheDocument();
    expect(within(list).getAllByRole("button", { name: /View source/ })).toHaveLength(1);
  });

  test("filters are sent to the API", async () => {
    const calls = mockFetch(baseRoutes());
    await open("Evidence");
    await screen.findByRole("list", { name: "Evidence items" });
    userEvent.selectOptions(screen.getByLabelText("Verification status"), "model_prediction");
    await waitFor(() => expect(calls.some((c) => c.path === `/patients/${PID}/evidence?verification=model_prediction`)).toBe(true));
  });

  test("View source opens the cited page with highlight, page navigation and a link to the original", async () => {
    mockFetch(baseRoutes());
    await open("Evidence");
    userEvent.click(await screen.findByRole("button", { name: /View source/ }));
    const dialog = await screen.findByRole("dialog", { name: "Source document" });
    const img = within(dialog).getByAltText(/Page 1 of lab_report_march.pdf/);
    expect(img.getAttribute("src")).toMatch(new RegExp(`/patients/${PID}/files/f1/pages/1/image\\?highlight=Glucose%20150%20mg%2FdL$`));
    expect(await within(dialog).findByText(/Page 1 of 2/)).toBeInTheDocument();
    expect(within(dialog).getByRole("link", { name: /Open original file/ }).getAttribute("href")).toMatch(/\/files\/f1\/content$/);

    userEvent.click(within(dialog).getByRole("button", { name: "Next page" }));
    const img2 = await within(dialog).findByAltText(/Page 2 of lab_report_march.pdf/);
    expect(img2.getAttribute("src")).toMatch(/pages\/2\/image$/); // highlight only on the cited page
    expect(within(dialog).getByText(/cited on page 1/)).toBeInTheDocument();

    fireEvent.keyDown(window, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  });

  test("a page that cannot be rendered shows an error", async () => {
    mockFetch(baseRoutes());
    await open("Evidence");
    userEvent.click(await screen.findByRole("button", { name: /View source/ }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.error(within(dialog).getByAltText(/Page 1/));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent(/could not be shown/);
  });
});

describe("changes", () => {
  const change = { change_id: "c1", category: "medication", change_type: "dose_change", subject: "losartan", status: "pending",
    message: "Losartan changed from 50 mg to 100 mg.", previous: { dose: "50 mg" }, current: { dose: "100 mg" }, filename: "lab_report_march.pdf" };

  test("pending changes can be accepted and are proposals only", async () => {
    let status = "pending";
    const calls = mockFetch(baseRoutes([
      ["GET", `/patients/${PID}/changes`, () => [{ ...change, status }]],
      ["POST", `/patients/${PID}/changes/c1/resolve`, (m, { body }) => { status = body.action === "accept" ? "accepted" : "dismissed"; return { ...change, status }; }],
    ]));
    await open("What changed?");
    const pending = await screen.findByRole("list", { name: "Pending changes" });
    expect(within(pending).getByText(/50 mg to 100 mg/)).toBeInTheDocument();
    expect(within(pending).getByText(/Dose: 50 mg/)).toBeInTheDocument();
    expect(screen.getByText(/Nothing is applied to the saved profile until you accept/)).toBeInTheDocument();
    userEvent.click(within(pending).getByRole("button", { name: /Accept/ }));
    await waitFor(() => expect(screen.queryByRole("list", { name: "Pending changes" })).not.toBeInTheDocument());
    expect(JSON.parse(calls.find((c) => c.path.endsWith("/resolve")).options.body)).toEqual({ action: "accept" });
    expect(screen.getByText("accepted")).toBeInTheDocument();
  });

  test("empty state", async () => {
    mockFetch(baseRoutes());
    await open("What changed?");
    expect(await screen.findByText("No changes detected")).toBeInTheDocument();
  });
});

describe("floating smart medical chat", () => {
  const records = {
    status: "answered", intent: "labs", generated_by: "deterministic",
    answer: "**Glucose** was 150 mg/dL [1].\n\n- Previous: 126\n- Change: +24",
    citations: [{ id: 1, type: "document", filename: "lab_report_march.pdf", file_id: "f1", page: 1, excerpt: "Glucose 150 mg/dL", run_id: "run_1", verification_status: "verified_from_source" }],
    limitations: ["Answers are limited to information recorded for this patient."],
    disclaimer: "Decision-support only.",
  };
  const knowledge = {
    status: "answered", intent: "medical_knowledge", generated_by: "llm",
    answer: "Hypertension is **high blood pressure** [1].\n\n| Level | Meaning |\n|---|---|\n| 140/90 | High |",
    citations: [{ id: 1, type: "medical_source", kind: "medlineplus", title: "High Blood Pressure", source_name: "MedlinePlus", url: "https://medlineplus.gov/highbloodpressure.html", excerpt: "Blood pressure is the force of blood." }],
    limitations: [],
  };
  const openChat = async (extra = []) => {
    const calls = mockFetch(baseRoutes(extra));
    render(<App />);
    userEvent.click(await screen.findByRole("button", { name: /Maria Santos/ }));
    await screen.findByRole("tab", { name: "Overview" });
    userEvent.click(screen.getByRole("button", { name: "Open chat assistant" }));
    return calls;
  };

  test("a round button bottom-right opens and closes the chat panel", async () => {
    mockFetch(baseRoutes());
    render(<App />);
    expect(screen.queryByRole("button", { name: "Open chat assistant" })).not.toBeInTheDocument(); // not on the patients list
    userEvent.click(await screen.findByRole("button", { name: /Maria Santos/ }));
    const fab = await screen.findByRole("button", { name: "Open chat assistant" });
    expect(fab.closest(".fchat-root")).not.toBeNull();
    expect(screen.queryByRole("dialog", { name: "Smart Medical Chat" })).not.toBeInTheDocument();
    userEvent.click(fab);
    const panel = screen.getByRole("dialog", { name: "Smart Medical Chat" });
    expect(within(panel).getByText(/Ask about Maria Santos/)).toBeInTheDocument();
    userEvent.click(within(panel).getByRole("button", { name: "Close chat window" }));
    expect(screen.queryByRole("dialog", { name: "Smart Medical Chat" })).not.toBeInTheDocument();
  });

  test("offers suggestions for patient questions and for general medical knowledge", async () => {
    await openChat();
    expect(screen.getByText("About this patient")).toBeInTheDocument();
    expect(screen.getByText("General medical knowledge")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "What medications is the patient taking?" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "What is hypertension?" })).toBeInTheDocument();
  });

  test("patient answers render markdown, a records badge and clickable patient citations", async () => {
    const calls = await openChat([["POST", `/patients/${PID}/chat`, () => records]]);
    userEvent.type(screen.getByLabelText("Ask a question"), "What was the latest glucose?");
    userEvent.click(screen.getByRole("button", { name: "Send" }));

    const panel = screen.getByRole("dialog", { name: "Smart Medical Chat" });
    const strong = await within(panel).findByText("Glucose");
    expect(strong.tagName).toBe("STRONG");
    expect(screen.getByText("Previous: 126").tagName).toBe("LI");
    expect(screen.getByText("From patient records")).toBeInTheDocument();
    expect(screen.getByText("What was the latest glucose?")).toBeInTheDocument();
    const sources = screen.getByRole("list", { name: "Sources" });
    expect(within(sources).getByText("lab_report_march.pdf")).toBeInTheDocument();
    expect(within(sources).getByText(/page 1/)).toBeInTheDocument();
    expect(within(sources).getByText("Verified from source")).toBeInTheDocument();
    const post = calls.find((c) => c.method === "POST");
    expect(post.path).toBe(`/patients/${PID}/chat`);
    expect(JSON.parse(post.options.body)).toEqual({ question: "What was the latest glucose?", history: [] });

    userEvent.click(within(sources).getByRole("button", { name: /View source/ }));
    expect(await screen.findByRole("dialog", { name: "Source document" })).toBeInTheDocument();
  });

  test("medical-knowledge answers show tables, a knowledge badge and external source links", async () => {
    await openChat([["POST", `/patients/${PID}/chat`, () => knowledge]]);
    userEvent.click(screen.getByRole("button", { name: "What is hypertension?" }));
    expect(await screen.findByText("From patient records", {}, { timeout: 100 }).catch(() => null)).toBeNull();
    expect(await screen.findByText("Medical knowledge")).toBeInTheDocument();
    expect(screen.getByText("high blood pressure").tagName).toBe("STRONG");
    expect(within(screen.getByRole("dialog", { name: "Smart Medical Chat" })).getByRole("table")).toBeInTheDocument();
    const link = screen.getByRole("link", { name: /High Blood Pressure/ });
    expect(link).toHaveAttribute("href", "https://medlineplus.gov/highbloodpressure.html");
    expect(link).toHaveAttribute("target", "_blank");
    expect(link.getAttribute("rel")).toMatch(/noreferrer/);
    expect(screen.getByText("MedlinePlus")).toBeInTheDocument();
    expect(screen.getByText(/Written by an AI assistant using only the sources above/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /View source/ })).not.toBeInTheDocument();
  });

  test("not-enough-evidence and declined answers are labelled and carry no invented sources", async () => {
    const responses = [
      { status: "insufficient_evidence", intent: "search", answer: "The records do not contain this information.", citations: [], limitations: [] },
      { status: "declined", intent: "clinical_advice", answer: "I can't recommend treatment.", citations: [], limitations: [] },
    ];
    await openChat([["POST", `/patients/${PID}/chat`, () => responses.shift()]]);
    const input = screen.getByLabelText("Ask a question");
    userEvent.type(input, "Any history of asthma?{enter}");
    expect(await screen.findByText("Not enough evidence")).toBeInTheDocument();
    userEvent.type(input, "Should I stop warfarin?{enter}");
    expect(await screen.findByText("Can’t help with that")).toBeInTheDocument();
    expect(screen.queryByRole("list", { name: "Sources" })).not.toBeInTheDocument();
  });

  test("errors are shown, the conversation scrolls on its own and survives closing the panel", async () => {
    await openChat([["POST", `/patients/${PID}/chat`, () => reply(500, { detail: "chat backend down" })]]);
    expect(screen.getByLabelText("Conversation")).toHaveClass("scroll-region");
    userEvent.click(screen.getByRole("button", { name: "What is hypertension?" }));
    expect(await screen.findByText(/chat backend down/)).toBeInTheDocument();
    userEvent.click(screen.getByRole("button", { name: "Close chat window" }));
    userEvent.click(screen.getByRole("button", { name: "Open chat assistant" }));
    expect(screen.getByText("What is hypertension?")).toBeInTheDocument();
  });

  test("a thinking indicator shows while waiting and is replaced by the answer", async () => {
    let release;
    const gate = new Promise((r) => { release = r; });
    await openChat([["POST", `/patients/${PID}/chat`, async () => { await gate; return records; }]]);
    const input = screen.getByLabelText("Ask a question");
    userEvent.type(input, "What was the latest glucose?{enter}");
    const thinking = await screen.findByTestId("thinking");
    expect(thinking).toHaveTextContent(/Thinking/);
    expect(input.nextSibling).toBeDisabled();
    release();
    expect(await screen.findByText("From patient records")).toBeInTheDocument();
    expect(screen.queryByTestId("thinking")).not.toBeInTheDocument();
  });

  test("the previous messages (max 6) are sent as history with the next question", async () => {
    let n = 0;
    const calls = await openChat([["POST", `/patients/${PID}/chat`, () => ({ ...records, answer: `Answer ${++n}` })]]);
    const input = screen.getByLabelText("Ask a question");
    for (let i = 1; i <= 5; i += 1) {
      userEvent.type(input, `Question ${i}{enter}`);
      await screen.findByText(`Answer ${i}`);
    }
    const posts = calls.filter((c) => c.method === "POST").map((c) => JSON.parse(c.options.body));
    expect(posts[0].history).toEqual([]);
    expect(posts[1].history).toEqual([{ role: "user", content: "Question 1" }, { role: "assistant", content: "Answer 1" }]);
    expect(posts[4].history).toHaveLength(6);
    expect(posts[4].history[0]).toEqual({ role: "user", content: "Question 2" });
    expect(posts[4].history.every((h) => ["user", "assistant"].includes(h.role) && typeof h.content === "string")).toBe(true);
    expect(posts[4].question).toBe("Question 5");
  });

  test("llm_unavailable is a red error bubble; out_of_scope is a friendly medical-topics-only bubble", async () => {
    const responses = [
      { status: "llm_unavailable", intent: "medical_knowledge", answer: "The AI assistant is not connected, so I cannot answer medical questions right now.", citations: [], limitations: [] },
      { status: "out_of_scope", intent: "out_of_scope", answer: "I'm specialised in medical topics, so I can't help with that one.", citations: [], limitations: [] },
      { status: "answered", intent: "medical_knowledge", generated_by: "llm", rephrased: true, answer: "Simpler wording [1].", citations: [], limitations: [] },
    ];
    await openChat([["POST", `/patients/${PID}/chat`, () => responses.shift()]]);
    const input = screen.getByLabelText("Ask a question");
    userEvent.type(input, "What is hypertension?{enter}");
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("The AI assistant is not connected");
    expect(alert).toHaveTextContent("AI assistant not connected");
    expect(alert).toHaveClass("kind-llm-down");
    userEvent.type(input, "Who won the football game?{enter}");
    expect(await screen.findByText("Medical topics only")).toBeInTheDocument();
    expect(screen.getByText(/specialised in medical topics/)).toBeInTheDocument();
    userEvent.type(input, "Explain that again{enter}");
    expect(await screen.findByText("new wording")).toBeInTheDocument();
    expect(screen.getByText("AI")).toBeInTheDocument();
  });

  test("an amber strip explains when the AI is offline; a green dot shows when connected; unknown shows nothing", async () => {
    await openChat([["GET", "/chat/status", { llm_configured: false, llm_connected: false, message: "AI assistant offline – patient-record questions still work, medical questions need it" }]]);
    expect(await screen.findByText(/AI assistant offline/)).toBeInTheDocument();
    expect(screen.queryByText("AI connected")).not.toBeInTheDocument();
  });

  test("connected AI shows the green dot", async () => {
    await openChat([["GET", "/chat/status", { llm_configured: true, llm_connected: true, message: "ok" }]]);
    expect(await screen.findByText("AI connected")).toBeInTheDocument();
    expect(screen.queryByText(/AI assistant offline/)).not.toBeInTheDocument();
  });

  test("a failing status call is treated as unknown (no strip, chat still usable)", async () => {
    await openChat([["GET", "/chat/status", () => reply(500, { detail: "boom" })]]);
    await waitFor(() => expect(global.fetch.calls.some((c) => c.path === "/chat/status")).toBe(true));
    expect(screen.queryByText(/AI assistant offline/)).not.toBeInTheDocument();
    expect(screen.queryByText("AI connected")).not.toBeInTheDocument();
    expect(screen.getByLabelText("Ask a question")).toBeEnabled();
  });

  test("an empty question cannot be sent", async () => {
    const calls = await openChat();
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
    expect(calls.some((c) => c.method === "POST")).toBe(false);
  });
});


describe("new-patient guidance", () => {
  const openPatient = async () => {
    render(<App />);
    userEvent.click(await screen.findByRole("button", { name: /Maria Santos/ }));
    await screen.findByRole("tab", { name: "Overview" });
  };

  test("shows once for a patient with no files, offers a way to the Files tab and can be dismissed", async () => {
    mockFetch(baseRoutes([["GET", `/patients/${PID}/files`, []]]));
    await openPatient();
    const hint = await screen.findByRole("note");
    expect(hint).toHaveTextContent(/New patient/);
    expect(hint).toHaveTextContent(/upload a report or chest X-ray/);
    userEvent.click(within(hint).getByRole("button", { name: "Go to Files" }));
    expect(screen.getByRole("tab", { name: "Files" })).toHaveAttribute("aria-selected", "true");
    userEvent.click(within(screen.getByRole("note")).getByRole("button", { name: "Dismiss this tip" }));
    expect(screen.queryByRole("note")).not.toBeInTheDocument();
  });

  test("never shows for a patient who already has files", async () => {
    mockFetch(baseRoutes());
    await openPatient();
    await waitFor(() => expect(global.fetch.calls.some((c) => c.path === `/patients/${PID}/files`)).toBe(true));
    expect(screen.queryByRole("note")).not.toBeInTheDocument();
  });

  test("disappears automatically after the first upload", async () => {
    let uploaded = [];
    const saved = { ...files[0], file_id: "f9", filename: "first.pdf" };
    mockFetch(baseRoutes([
      ["GET", `/patients/${PID}/files`, () => uploaded],
      ["POST", `/patients/${PID}/files`, () => { uploaded = [saved]; return reply(201, saved); }],
    ]));
    await openPatient();
    expect(await screen.findByRole("note")).toBeInTheDocument();
    userEvent.click(screen.getByRole("tab", { name: "Files" }));
    const input = await screen.findByLabelText("Medical PDF Report");
    userEvent.upload(input, new File(["%PDF-1.4 x"], "first.pdf", { type: "application/pdf" }));
    await waitFor(() => expect(screen.queryByRole("note")).not.toBeInTheDocument());
  });
});
