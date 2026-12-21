import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "../App";
import { PID, baseRoutes, files, mockFetch, reply } from "../testUtils";

const openFiles = async () => {
  render(<App />);
  userEvent.click(await screen.findByRole("button", { name: /Maria Santos/ }));
  userEvent.click(await screen.findByRole("tab", { name: "Files" }));
  await screen.findByRole("list", { name: "Patient files" });
};

const file = (name, type, size = 1000) => {
  const f = new File(["x".repeat(size)], name, { type });
  return f;
};

describe("file upload", () => {
  test("the X-ray and report upload cards sit side by side before anything else", async () => {
    mockFetch(baseRoutes());
    await openFiles();
    const grid = document.querySelector(".upload-grid");
    expect(grid).not.toBeNull();
    const cards = within(grid).getAllByRole("heading", { level: 4 }).map((h) => h.textContent);
    expect(cards).toEqual(["Chest X-ray", "Medical PDF Report"]);
    expect(screen.getByText("Upload a chest X-ray image for analysis.", { exact: false })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Choose image/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Choose PDF/ })).toBeInTheDocument();
    expect(screen.getByText("PNG or JPG · Max 10 MB")).toBeInTheDocument();
    expect(screen.getByText("PDF only · Max 10 MB")).toBeInTheDocument();
    // grid is the first thing on the tab, above the list of uploaded files
    const section = grid.closest(".upload-section");
    expect(section.compareDocumentPosition(screen.getByRole("list", { name: "Patient files" })) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  test("a PDF dropped on the X-ray card is refused before any upload", async () => {
    const calls = mockFetch(baseRoutes());
    await openFiles();
    const card = screen.getByTestId("upload-card-xray");
    fireEvent.drop(card, { dataTransfer: { files: [file("report.pdf", "application/pdf")] } });
    expect(await screen.findByText(/not the right type for this box/)).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST")).toBe(false);
  });

  test("uploads into the selected patient and shows validation warnings", async () => {
    const saved = {
      ...files[1], file_id: "f9", filename: "scan.png",
      warnings: [{ code: "low_contrast", severity: "warning", blocking: false, message: "Image has very low contrast." }],
    };
    const calls = mockFetch(baseRoutes([["POST", `/patients/${PID}/files`, () => reply(201, saved)]]));
    await openFiles();
    userEvent.upload(screen.getByTestId("xray-input"), file("scan.png", "image/png"));

    const results = await screen.findByRole("list", { name: "Chest X-ray upload results" });
    expect(within(results).getByText("scan.png")).toBeInTheDocument();
    expect(within(results).getByText(/Saved as chest X-ray/)).toBeInTheDocument();
    expect(within(results).getByText(/very low contrast/)).toBeInTheDocument();
    const post = calls.find((c) => c.method === "POST");
    expect(post.path).toBe(`/patients/${PID}/files`);
    expect(post.options.body).toBeInstanceOf(FormData);
    expect(results).toHaveClass("scroll-region");
  });

  test("rejects unsupported, empty and oversized files before uploading", async () => {
    const calls = mockFetch(baseRoutes());
    await openFiles();
    userEvent.upload(screen.getByTestId("report-input"), [
      file("notes.txt", "text/plain"),
      file("empty.pdf", "application/pdf", 0),
      new File([new ArrayBuffer(10 * 1024 * 1024 + 1)], "huge.pdf", { type: "application/pdf" }),
    ], { applyAccept: false });
    const results = await screen.findByRole("list", { name: "Medical PDF Report upload results" });
    expect(within(results).getByText(/"notes.txt" is not supported/)).toBeInTheDocument();
    expect(within(results).getByText(/"empty.pdf" is empty/)).toBeInTheDocument();
    expect(within(results).getByText(/"huge.pdf" is larger than 10 MB/)).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST")).toBe(false);
  });

  test("shows the server's rejection for a corrupt file", async () => {
    mockFetch(baseRoutes([["POST", `/patients/${PID}/files`, () => reply(415, { detail: "The file content is not a valid PDF." })]]));
    await openFiles();
    userEvent.upload(screen.getByTestId("report-input"), file("fake.pdf", "application/pdf"));
    expect(await screen.findByText(/not a valid PDF/)).toBeInTheDocument();
  });

  test("lists files with identity status and long names wrap in a scroll container", async () => {
    const long = { ...files[0], file_id: "f7", filename: `${"very_long_report_name_".repeat(8)}.pdf` };
    mockFetch(baseRoutes([["GET", `/patients/${PID}/files`, [...files, long]]]));
    await openFiles();
    const list = screen.getByRole("list", { name: "Patient files" });
    expect(list).toHaveClass("scroll-region");
    expect(screen.getAllByText("Not independently verified").length).toBeGreaterThan(0);
    expect(screen.getByText(long.filename)).toHaveClass("wrap");
    expect(screen.getByText(/Image is small/)).toBeInTheDocument();
  });

  test("an ID conflict can be confirmed by the user and the list refreshes", async () => {
    let state = "conflict";
    const conflictFile = () => ({
      ...files[0], identity_status: state, document_patient_id: "PT-OTHER-9",
      warnings: [{ code: "patient_id_conflict", severity: "blocking", blocking: true, message: "Document names PT-OTHER-9, not this patient." }],
    });
    const calls = mockFetch(baseRoutes([
      ["GET", `/patients/${PID}/files`, () => [conflictFile()]],
      ["POST", /acknowledge-identity$/, () => { state = "conflict_acknowledged"; return conflictFile(); }],
    ]));
    await openFiles();
    expect(screen.getByText("ID conflict – review required")).toBeInTheDocument();
    expect(screen.getByText(/Blocks analysis/)).toBeInTheDocument();
    userEvent.click(screen.getByRole("button", { name: /Confirm this document belongs to this patient/ }));
    expect(await screen.findByText("Conflict reviewed by user")).toBeInTheDocument();
    expect(calls.some((c) => c.path === `/patients/${PID}/files/f1/acknowledge-identity`)).toBe(true);
    expect(screen.queryByRole("button", { name: /Confirm this document/ })).not.toBeInTheDocument();
  });

  test("delete needs confirmation and shows the server's 409", async () => {
    const calls = mockFetch(baseRoutes([["DELETE", /\/files\/f1$/, () => reply(409, { detail: "File is used by an analysis." })]]));
    await openFiles();
    userEvent.click(screen.getByRole("button", { name: "Delete lab_report_march.pdf" }));
    expect(calls.some((c) => c.method === "DELETE")).toBe(false);
    userEvent.click(screen.getByRole("button", { name: "Confirm delete" }));
    expect(await screen.findByText(/used by an analysis/)).toBeInTheDocument();
  });

  test("empty state", async () => {
    mockFetch(baseRoutes([["GET", `/patients/${PID}/files`, []]]));
    render(<App />);
    userEvent.click(await screen.findByRole("button", { name: /Maria Santos/ }));
    userEvent.click(await screen.findByRole("tab", { name: "Files" }));
    expect(await screen.findByText("No files uploaded yet")).toBeInTheDocument();
  });
});
