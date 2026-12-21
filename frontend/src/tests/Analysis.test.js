import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "../App";
import { PID, baseRoutes, mockFetch, reply, run, runDetail } from "../testUtils";

const open = async (tabName) => {
  render(<App />);
  userEvent.click(await screen.findByRole("button", { name: /Maria Santos/ }));
  userEvent.click(await screen.findByRole("tab", { name: tabName }));
};

const validation = (over = {}) => ({
  can_proceed: true, blocking: [], warnings: [], skipped: [],
  files_to_analyze: [{ file_id: "f1", filename: "lab_report_march.pdf", kind: "document" }, { file_id: "f2", filename: "chest.png", kind: "xray" }],
  ...over,
});

describe("analyses", () => {
  test("shows saved history and opens the latest report with alerts and PDF button", async () => {
    mockFetch(baseRoutes());
    await open("Analyses");
    const history = await screen.findByRole("list", { name: "Analysis history" });
    expect(within(history).getByText("run_1")).toBeInTheDocument();
    expect(history).toHaveClass("scroll-region");
    expect(await screen.findByText("Medical Analysis Report")).toBeInTheDocument();
    expect(screen.getByLabelText("Alerts")).toHaveTextContent("Apixaban + Bivalirudin");
    expect(screen.getByText("Losartan 100 mg · p.1")).toBeInTheDocument();
    expect(screen.getByText(/ref 70-99, high/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Download PDF/ })).toBeInTheDocument();
  });

  test("empty state when nothing was analyzed", async () => {
    mockFetch(baseRoutes([["GET", `/patients/${PID}/analyses`, []]]));
    await open("Analyses");
    expect(await screen.findByText("No analyses yet")).toBeInTheDocument();
  });

  test("pre-analysis review lists blocking files and prevents starting", async () => {
    const calls = mockFetch(baseRoutes([
      ["POST", `/patients/${PID}/validate`, () => validation({
        can_proceed: false,
        blocking: [{ file_id: "f1", filename: "lab_report_march.pdf", code: "patient_id_conflict", message: "Document names a different patient ID." }],
        warnings: [{ code: "low_resolution", severity: "warning", blocking: false, message: "Image is small; it will be upscaled.", file_id: "f2", filename: "chest.png" }],
      })],
    ]));
    await open("Analyses");
    userEvent.click(await screen.findByRole("button", { name: /^Run analysis/ }));
    const panel = await screen.findByLabelText("Pre-analysis review");
    expect(within(panel).getByText("Analysis cannot start yet")).toBeInTheDocument();
    expect(within(panel).getByText(/different patient ID/)).toBeInTheDocument();
    expect(within(panel).getByText(/Image is small/)).toBeInTheDocument();
    expect(within(panel).getByRole("button", { name: /Start analysis/ })).toBeDisabled();
    expect(calls.some((c) => c.path.endsWith("/analyses") && c.method === "POST")).toBe(false);
    userEvent.click(within(panel).getByRole("button", { name: "Review in Files" }));
    expect(await screen.findByRole("tab", { name: "Files" })).toHaveAttribute("aria-selected", "true");
  });

  test("starts a NEW run and shows the real per-agent status while polling", async () => {
    let polls = 0;
    const done = { ...run, run_id: "run_2", agents: [
      { agent_name: "document_agent", status: "completed", duration_seconds: 0.5 },
      { agent_name: "xray_agent", status: "completed", duration_seconds: 1.5 },
    ] };
    const running = { ...done, status: "running", agents: [
      { agent_name: "document_agent", status: "completed", duration_seconds: 0.5 },
      { agent_name: "xray_agent", status: "running", duration_seconds: null },
    ] };
    let runs = [run];
    const calls = mockFetch(baseRoutes([
      ["POST", `/patients/${PID}/validate`, () => validation()],
      ["POST", `/patients/${PID}/analyses`, () => reply(202, { run_id: "run_2", status: "pending" })],
      ["GET", "/analysis/run_2/status", () => {
        polls += 1;
        if (polls > 1) runs = [done, run];
        return polls === 1 ? running : done;
      }],
      ["GET", `/patients/${PID}/analyses`, () => runs],
      ["GET", `/patients/${PID}/analyses/run_2`, { ...runDetail, run_id: "run_2", report: { ...runDetail.report, report_id: "rep_2", run_id: "run_2" } }],
    ]));
    await open("Analyses");
    userEvent.click(await screen.findByRole("button", { name: /^Run analysis/ }));
    const panel = await screen.findByLabelText("Pre-analysis review");
    expect(within(panel).getByText("chest.png")).toBeInTheDocument();
    userEvent.click(within(panel).getByRole("button", { name: /Start analysis/ }));

    const steps = await screen.findByRole("list", { name: "Live agent status" });
    expect(await within(steps).findByText("running")).toBeInTheDocument();
    expect(within(steps).getByText("Xray Agent")).toBeInTheDocument();

    await waitFor(() => expect(screen.queryByText("Analysis in progress")).not.toBeInTheDocument(), { timeout: 5000 });
    // history now has both runs; the older one is still there (never overwritten)
    const history = await screen.findByRole("list", { name: "Analysis history" });
    await waitFor(() => expect(within(history).getByText("run_2")).toBeInTheDocument());
    expect(within(history).getByText("run_1")).toBeInTheDocument();
    expect(calls.some((c) => c.path === `/patients/${PID}/analyses/run_2`)).toBe(true);
  }, 15000);

  test("a failed run shows its error", async () => {
    mockFetch(baseRoutes([
      ["POST", `/patients/${PID}/validate`, () => validation()],
      ["POST", `/patients/${PID}/analyses`, () => reply(202, { run_id: "run_3", status: "pending" })],
      ["GET", "/analysis/run_3/status", () => ({ ...run, run_id: "run_3", status: "failed", error: "model weights missing",
        agents: [{ agent_name: "xray_agent", status: "failed", duration_seconds: 0.1, detail: "model weights missing" }] })],
    ]));
    await open("Analyses");
    userEvent.click(await screen.findByRole("button", { name: /^Run analysis/ }));
    userEvent.click(await screen.findByRole("button", { name: /Start analysis/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("model weights missing");
    expect(screen.getByText("Analysis failed")).toBeInTheDocument();
  });

  test("the server's 409 on start is displayed", async () => {
    mockFetch(baseRoutes([
      ["POST", `/patients/${PID}/validate`, () => validation()],
      ["POST", `/patients/${PID}/analyses`, () => reply(409, { detail: { code: "blocking_files", message: "Some files need review before analysis can start.", blocking: [] } })],
    ]));
    await open("Analyses");
    userEvent.click(await screen.findByRole("button", { name: /^Run analysis/ }));
    userEvent.click(await screen.findByRole("button", { name: /Start analysis/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Some files need review");
  });
});

describe("PDF download", () => {
  test("downloads the generated PDF using the server file name", async () => {
    const pdf = new Blob(["%PDF-1.4"], { type: "application/pdf" });
    const calls = mockFetch(baseRoutes([
      ["GET", "/reports/rep_1/pdf", () => reply(200, pdf, { "Content-Disposition": 'attachment; filename="healthcare_report_rep_1.pdf"' })],
    ]));
    const click = jest.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    await open("Analyses");
    userEvent.click(await screen.findByRole("button", { name: /Download PDF/ }));
    await waitFor(() => expect(click).toHaveBeenCalled());
    expect(calls.some((c) => c.path === "/reports/rep_1/pdf")).toBe(true);
    expect(window.URL.createObjectURL).toHaveBeenCalled();
    click.mockRestore();
  });

  test("shows an error if the PDF cannot be generated", async () => {
    mockFetch(baseRoutes([["GET", "/reports/rep_1/pdf", () => reply(500, { detail: "PDF generation failed" })]]));
    await open("Analyses");
    userEvent.click(await screen.findByRole("button", { name: /Download PDF/ }));
    expect(await screen.findByText(/PDF generation failed/)).toBeInTheDocument();
  });
});
