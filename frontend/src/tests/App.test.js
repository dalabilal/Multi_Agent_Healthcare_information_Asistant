import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "../App";
import { PID, baseRoutes, mockFetch, patient, reply } from "../testUtils";

const openProfile = async () => {
  render(<App />);
  userEvent.click(await screen.findByRole("button", { name: /Maria Santos/ }));
  await screen.findByRole("tablist", { name: /patient sections/i });
};

describe("patients page", () => {
  test("shows a real backend status and the patient list", async () => {
    mockFetch(baseRoutes());
    render(<App />);
    expect(await screen.findByText("Backend online")).toBeInTheDocument();
    const list = await screen.findByRole("list", { name: "Patients" });
    expect(within(list).getByText("Maria Santos")).toBeInTheDocument();
    expect(within(list).getByText(PID)).toBeInTheDocument();
    expect(list).toHaveClass("scroll-region");
  });

  test("reports an unreachable backend instead of claiming it is ready", async () => {
    global.fetch = jest.fn().mockRejectedValue(new TypeError("network"));
    render(<App />);
    expect(await screen.findByText("Backend unreachable")).toBeInTheDocument();
    expect(await screen.findByRole("alert")).toHaveTextContent(/could not reach the server/i);
  });

  test("shows an empty state", async () => {
    mockFetch([["GET", "/health", {}], ["GET", /^\/patients/, []]]);
    render(<App />);
    expect(await screen.findByText("No patients yet")).toBeInTheDocument();
  });

  test("searches by name or ID through the API", async () => {
    const calls = mockFetch(baseRoutes());
    render(<App />);
    await screen.findByText("Maria Santos");
    userEvent.type(screen.getByLabelText(/search patients/i), "AAAA11");
    await waitFor(() =>
      expect(calls.some((c) => c.path === "/patients?search=AAAA11")).toBe(true),
    );
  });

  test("selecting a patient opens the profile with the permanent ID", async () => {
    mockFetch(baseRoutes());
    await openProfile();
    expect(screen.getByRole("heading", { name: "Maria Santos" })).toBeInTheDocument();
    expect(screen.getAllByText(PID).length).toBeGreaterThan(0);
  });
});

describe("registration", () => {
  const fillAndSubmit = () => {
    userEvent.click(screen.getByRole("button", { name: /Add patient/i }));
  };

  test("sends the entered data, never an ID, and opens the new profile", async () => {
    const created = { ...patient, patient_id: "PT-NEW-1", full_name: "Ana Lima" };
    const calls = mockFetch(baseRoutes([
      ["POST", "/patients", () => reply(201, created)],
      ["GET", "/patients/PT-NEW-1", created],
      ["GET", "/patients/PT-NEW-1/overview", { ...JSON.parse(JSON.stringify(require("../testUtils").overview)), patient: created }],
      ["GET", "/patients/PT-NEW-1/analyses", []],
    ]));
    render(<App />);
    await screen.findByText("Maria Santos");
    fillAndSubmit();
    userEvent.type(screen.getByLabelText(/Full name/), "Ana Lima");
    userEvent.type(screen.getByLabelText("Age"), "40");
    userEvent.selectOptions(screen.getByLabelText("Sex"), "Female");
    userEvent.type(screen.getByLabelText("Current medications"), "metformin, losartan");
    userEvent.click(screen.getByRole("button", { name: /Register patient/i }));

    expect(await screen.findByRole("heading", { name: "Ana Lima" })).toBeInTheDocument();
    const post = calls.find((c) => c.method === "POST");
    const body = JSON.parse(post.options.body);
    expect(body).toMatchObject({ full_name: "Ana Lima", age: 40, sex: "Female", medications: ["metformin", "losartan"] });
    expect(body).not.toHaveProperty("patient_id");
    expect(post.path).toBe("/patients");
  });

  test("requires a name before calling the API", async () => {
    const calls = mockFetch(baseRoutes());
    render(<App />);
    await screen.findByText("Maria Santos");
    fillAndSubmit();
    userEvent.click(screen.getByRole("button", { name: /Register patient/i }));
    expect(await screen.findByText(/Full name is required/)).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST")).toBe(false);
  });

  test("asks before creating a possible duplicate, then retries with confirmation", async () => {
    const created = { ...patient, patient_id: "PT-DUP-2" };
    const calls = mockFetch(baseRoutes([
      ["POST", "/patients", () => reply(409, { detail: { code: "possible_duplicate", message: "A patient with the same name, age and sex already exists.", existing_patient_ids: [PID] } })],
      ["POST", "/patients?confirm_duplicate=true", () => reply(201, created)],
      ["GET", "/patients/PT-DUP-2", created],
      ["GET", "/patients/PT-DUP-2/overview", require("../testUtils").overview],
      ["GET", "/patients/PT-DUP-2/analyses", []],
    ]));
    render(<App />);
    await screen.findByText("Maria Santos");
    fillAndSubmit();
    userEvent.type(screen.getByLabelText(/Full name/), "Maria Santos");
    userEvent.click(screen.getByRole("button", { name: /Register patient/i }));

    const dialog = await screen.findByRole("alertdialog", { name: /possible duplicate/i });
    expect(within(dialog).getByText(PID)).toBeInTheDocument();
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(1);

    userEvent.click(within(dialog).getByRole("button", { name: /Create anyway/i }));
    await waitFor(() => expect(calls.some((c) => c.path === "/patients?confirm_duplicate=true")).toBe(true));
    expect(await screen.findByRole("tablist", { name: /patient sections/i })).toBeInTheDocument();
  });

  test("shows server validation errors", async () => {
    mockFetch(baseRoutes([["POST", "/patients", () => reply(422, { detail: [{ loc: ["body", "age"], msg: "too large" }] })]]));
    render(<App />);
    await screen.findByText("Maria Santos");
    fillAndSubmit();
    userEvent.type(screen.getByLabelText(/Full name/), "Old Person");
    userEvent.click(screen.getByRole("button", { name: /Register patient/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/age: too large/);
  });
});

describe("profile navigation and overview", () => {
  test("switches between all sections", async () => {
    mockFetch(baseRoutes());
    await openProfile();
    const tabs = within(screen.getByRole("tablist")).getAllByRole("tab").map((t) => t.textContent);
    expect(tabs).toEqual(["Overview", "Timeline", "Files", "Analyses", "Chest X-ray", "Medicine safety", "Evidence", "What changed?"]);

    expect(screen.getByRole("tab", { name: "Overview" })).toHaveAttribute("aria-selected", "true");
    userEvent.click(screen.getByRole("tab", { name: "Timeline" }));
    expect(await screen.findByTestId("horizontal-timeline")).toBeInTheDocument();
    userEvent.click(screen.getByRole("tab", { name: "Files" }));
    expect(await screen.findByRole("list", { name: "Patient files" })).toBeInTheDocument();
    // Chat is no longer a tab: it is a floating bubble that is always available on a profile.
    expect(screen.queryByRole("tab", { name: /chat/i })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Open chat assistant" })).toBeInTheDocument();
  });

  test("separates saved, document-mentioned and historical medications", async () => {
    mockFetch(baseRoutes());
    await openProfile();
    await screen.findByText("Current (saved profile)");
    expect(screen.getByText(/Mentioned in documents/)).toBeInTheDocument();
    expect(screen.getByText("Historical / discontinued")).toBeInTheDocument();
    expect(screen.getByText("Warfarin")).toBeInTheDocument();
    expect(screen.getByText("Discontinued")).toBeInTheDocument();
    expect(screen.getByText(/not assumed active/)).toBeInTheDocument();
  });

  test("shows lab values with the document's own reference range and the comparison", async () => {
    mockFetch(baseRoutes());
    await openProfile();
    expect(await screen.findByText("70-99")).toBeInTheDocument();
    expect(screen.getByText(/increased from 126 to 150/)).toBeInTheDocument();
  });

  test("an overview failure is shown with a retry", async () => {
    mockFetch(baseRoutes([["GET", `/patients/${PID}/overview`, () => reply(500, { detail: "boom" })]]));
    await openProfile();
    expect(await screen.findByRole("alert")).toHaveTextContent("boom");
    expect(screen.getByRole("button", { name: "Retry" })).toBeInTheDocument();
  });

  test("editing sends only a PATCH and keeps the patient ID", async () => {
    const calls = mockFetch(baseRoutes([["PATCH", `/patients/${PID}`, () => ({ ...patient, age: 55 })]]));
    await openProfile();
    userEvent.click(await screen.findByRole("button", { name: /Edit/ }));
    const age = screen.getByLabelText("Age");
    userEvent.clear(age);
    userEvent.type(age, "55");
    userEvent.click(screen.getByRole("button", { name: /Save changes/ }));
    await waitFor(() => expect(calls.some((c) => c.method === "PATCH")).toBe(true));
    const body = JSON.parse(calls.find((c) => c.method === "PATCH").options.body);
    expect(body.age).toBe(55);
    expect(body).not.toHaveProperty("patient_id");
  });
});
