import { render, screen, fireEvent } from "@testing-library/react";
import PatientForm, { toFormState, toPayload } from "../components/Patients/PatientForm";

// Invented test numbers only.
test("an empty ID number is left out, so the saved number is kept", () => {
  const form = toFormState({ full_name: "A", national_id_masked: "•••••6789", id_type: "national_id" });
  expect(form.nationalId).toBe("");
  expect(toPayload(form)).not.toHaveProperty("national_id");
});

test("a typed ID number is sent cleaned, with its type", () => {
  const form = { ...toFormState({ full_name: "A" }), nationalId: "123-456 789" };
  expect(toPayload(form)).toMatchObject({ id_type: "national_id", national_id: "123456789" });
});

test("removing the saved number sends an empty value", () => {
  const form = { ...toFormState({ full_name: "A", national_id_masked: "•••••6789" }), removeId: true };
  expect(toPayload(form).national_id).toBe("");
});

test("an invalid national ID is stopped in the form", () => {
  const onSubmit = jest.fn();
  render(<PatientForm submitLabel="Save" onSubmit={onSubmit} />);
  fireEvent.change(screen.getAllByRole("textbox")[0], { target: { value: "Test Person" } });
  fireEvent.change(screen.getByPlaceholderText(/Prevents duplicate patients/i), { target: { value: "12ab" } });
  fireEvent.click(screen.getByRole("button", { name: /save/i }));
  expect(onSubmit).not.toHaveBeenCalled();
  expect(screen.getByRole("alert")).toHaveTextContent(/5 to 12 digits/);
});
